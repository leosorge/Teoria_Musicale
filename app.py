import ctypes as ct
from threading import Lock

import io
import wave
import numpy as np
import streamlit as st

nomi = 'Do Do\u266f Re Mi\u266d Mi Fa Fa\u266f Sol La\u266d La Si\u266d Si'.split()
etichette = ['Accordo maggiore (3s)', 'Arpeggio maggiore (3x1s)', 'Accordo minore (3s)',
             'Arpeggio minore (3x1s)', 'Giro di 4 accordi con melodia(4x1s)']


fs = 22050
battito = round(fs * 1.0)  # Ogni battito dura esattamente 1.0 secondo
GIRO_CLASSICO = [(0, 4, (4, 4, 7)), (7, 4, (2, 7, 2)),
                 (9, 3, (0, 4, 0)), (5, 4, (9, 5, 0))]
GIRI = {
    "Classico": GIRO_CLASSICO,
    "Allegro": ((0, 4), (5, 4), (7, 4), (0, 4)),
    "Malinconico": ((0, 3), (8, 4), (3, 4), (10, 4)),
    "Thriller": ((0, 3), (1, 4), (0, 3), (0, 3)),
    "Tragico": ((0, 3), (10, 4), (8, 4), (7, 4)),
    "Kiss": ((0, 4), (4, 3), (9, 3), (5, 4)),
}

PROGRAMMI = {"Pianoforte": 0, "Chitarra": 24, "Sax": 65}


class BancoCampioni:
    def __init__(self):
        self.lib = ct.CDLL("libfluidsynth.so.3")
        puntatore, intero = ct.c_void_p, ct.c_int
        firme = {
            "new_fluid_settings": (puntatore, []),
            "delete_fluid_settings": (None, [puntatore]),
            "fluid_settings_setnum": (intero, [puntatore, ct.c_char_p, ct.c_double]),
            "fluid_settings_setint": (intero, [puntatore, ct.c_char_p, intero]),
            "new_fluid_synth": (puntatore, [puntatore]),
            "delete_fluid_synth": (None, [puntatore]),
            "fluid_synth_sfload": (intero, [puntatore, ct.c_char_p, intero]),
            "fluid_synth_program_select": (intero, [puntatore, intero, intero, intero, intero]),
            "fluid_synth_all_sounds_off": (intero, [puntatore, intero]),
            "fluid_synth_noteon": (intero, [puntatore, intero, intero, intero]),
            "fluid_synth_write_float": (intero, [puntatore, intero, puntatore, intero, intero,
                                                 puntatore, intero, intero]),
        }
        for nome, (risultato, argomenti) in firme.items():
            funzione = getattr(self.lib, nome)
            funzione.restype = risultato
            funzione.argtypes = argomenti

        self.lock = Lock()
        self.settings = self.lib.new_fluid_settings()
        self.lib.fluid_settings_setnum(self.settings, b"synth.sample-rate", fs)
        self.lib.fluid_settings_setint(self.settings, b"synth.reverb.active", 0)
        self.lib.fluid_settings_setint(self.settings, b"synth.chorus.active", 0)
        self.synth = self.lib.new_fluid_synth(self.settings)
        self.banco = self.lib.fluid_synth_sfload(
            self.synth, b"/usr/share/sounds/sf2/FluidR3_GM.sf2", 0)
        if self.banco < 0:
            self.lib.delete_fluid_synth(self.synth)
            self.lib.delete_fluid_settings(self.settings)
            raise RuntimeError("Impossibile caricare il banco di campioni FluidR3.")

    def nota(self, midi, durata, strumento):
        campioni = durata * battito
        lunghezza_buffer = (campioni + 63) // 64 * 64
        stereo = np.zeros((lunghezza_buffer, 2), dtype=np.float32)
        buffer = stereo.ctypes.data
        with self.lock:
            self.lib.fluid_synth_all_sounds_off(self.synth, 0)
            self.lib.fluid_synth_program_select(self.synth, 0, self.banco, 0, PROGRAMMI[strumento])
            self.lib.fluid_synth_noteon(self.synth, 0, midi, 88)
            self.lib.fluid_synth_write_float(self.synth, lunghezza_buffer, buffer, 0, 2, buffer, 1, 2)
        mono = stereo[:campioni].mean(axis=1)
        picco = np.max(np.abs(mono))
        if picco > 0:
            mono /= picco
        rilascio = round(.055 * fs)
        mono[-rilascio:] *= np.linspace(1, 0, rilascio)
        return mono


@st.cache_resource
def banco_campioni():
    return BancoCampioni()


@st.cache_data(max_entries=256, show_spinner=False)
def campiona_nota(midi, durata, strumento):
    return banco_campioni().nota(midi, durata, strumento)


def sostieni_campione(campione):
    # Compensa il decadimento senza riavviare il campione o alterarne l'attacco.
    finestra = fs // 10
    inviluppo = np.sqrt(np.mean(campione.reshape(-1, finestra) ** 2, axis=1))
    soglia = .32 * np.max(inviluppo[:4])
    guadagno = np.maximum(1, soglia / np.maximum(inviluppo, 1e-7))
    guadagno[:2] = 1
    centri = (np.arange(len(guadagno)) + .5) * finestra
    return campione * np.interp(np.arange(len(campione)), centri, guadagno)


def aggiungi(traccia, n, inizio, durata, volume, strumento, ottava=0, sostieni=False):
    campione = campiona_nota(60 + n % 12 + ottava, durata, strumento)
    if sostieni:
        campione = sostieni_campione(campione)
    offset = inizio * battito
    traccia[offset:offset + len(campione)] += volume * campione


def accordo(traccia, radice, terza, inizio, strumento, durata=3):
    for intervallo in (0, terza, 7):
        aggiungi(traccia, radice + intervallo, inizio, durata, .16, strumento,
                 sostieni=durata == 3)


def aggiungi_voci(prima_voce, seconda_voce, blocco, inizio, radice, terza, melodia, opzioni, strumenti_voci, battiti_blocco=3):
    numero_voci, movimenti_prima, ottava_prima, movimenti_seconda, battiti_seconda, movimento, ottava_seconda = opzioni
    strumento_prima, strumento_seconda = strumenti_voci
    note_prima = [(radice + n) % 12 for n in melodia]
    prima_attiva = numero_voci >= 1 and blocco in movimenti_prima
    if prima_attiva:
        if battiti_blocco == 1:
            # Nel giro di accordi, la melodia ha 1 sola nota per accordo (anzich\u00e9 3)
            aggiungi(prima_voce, note_prima[0], inizio, 1, .36, strumento_prima, ottava=ottava_prima)
        else:
            for posizione, n in enumerate(note_prima):
                aggiungi(prima_voce, n, inizio + posizione, 1, .36, strumento_prima, ottava=ottava_prima)

    if numero_voci != 2 or blocco not in movimenti_seconda:
        return
    note_accordo = [(radice + n) % 12 for n in (0, terza, 7)]
    posizioni = range(battiti_blocco) if battiti_seconda == 'Tutti' else (battiti_blocco - 1,)
    if movimento == 'Contrappunto':
        if battiti_blocco == 1:
            nota_scelta = min(note_accordo, key=lambda n: abs(n - note_prima[0]))
            aggiungi(seconda_voce, nota_scelta, inizio, 1, .34, strumento_seconda, ottava=ottava_seconda)
        else:
            nota_lunga = min(
                note_accordo,
                key=lambda n: sum(n == prima for prima in note_prima[:2]),
            )
            finali = [n for n in note_accordo if n != note_prima[2]]
            direzione_prima = note_prima[2] - note_prima[1]
            nota_finale = max(
                finali,
                key=lambda n: (
                    (n - nota_lunga) * direzione_prima < 0,
                    abs(n - nota_lunga),
                ),
            )
            if battiti_seconda == 'Tutti':
                aggiungi(seconda_voce, nota_lunga, inizio, 2, .34,
                         strumento_seconda, ottava=ottava_seconda)
            aggiungi(seconda_voce, nota_finale, inizio + 2, 1, .34,
                     strumento_seconda, ottava=ottava_seconda)
    elif movimento == 'Tiene la nota':
        if battiti_blocco == 1:
            nota_tenuta = note_accordo[0]
            aggiungi(seconda_voce, nota_tenuta, inizio, 1, .34, strumento_seconda, ottava=ottava_seconda)
        else:
            nota_tenuta = min(
                note_accordo,
                key=lambda n: sum(n == note_prima[i] for i in posizioni),
            )
            aggiungi(seconda_voce, nota_tenuta, inizio + posizioni[0],
                     len(posizioni), .34, strumento_seconda, ottava=ottava_seconda)
    else:
        for posizione in posizioni:
            nota_corrente = note_prima[posizione] if battiti_blocco > 1 else note_prima[0]
            alternativa = min(
                (n for n in note_accordo if n != nota_corrente),
                key=lambda n: abs(n - nota_corrente),
            )
            aggiungi(seconda_voce, alternativa, inizio + posizione, 1,
                     .34, strumento_seconda, ottava=ottava_seconda)

def genera_audio(radice, blocchi, opzioni, strumenti_tracce, preset):
    numero_voci = opzioni[0]
    strumento_accompagnamento, *strumenti_voci = strumenti_tracce
    # Calcolo dei secondi totali della traccia audio
    # Blocchi 0, 1, 2, 3 durano 3 secondi ciascuno. Il blocco 4 (giro) dura 4 secondi.
    secondi_totali = sum(4 if idx == 4 else 3 for idx in blocchi)
    
    traccia = np.zeros(secondi_totali * battito)
    prima_voce = np.zeros_like(traccia)
    seconda_voce = np.zeros_like(traccia)
    inizio = 0

    for i in blocchi:

        if i == 4:
            for posizione, accordo_giro in enumerate(GIRI[preset]):
                grado, terza = accordo_giro[:2]
                melodia = accordo_giro[2] if preset == "Classico" else (grado + terza,)
                radice_accordo = radice + grado
                # Ogni accordo nel giro dura esattamente 1 secondo (1 battito)
                if preset == "Thriller" and posizione == 2:
                    for intervallo in (0, terza, 7):
                        aggiungi(traccia, radice_accordo + intervallo, inizio, 2, .16,
                                 strumento_accompagnamento)
                elif preset != "Thriller" or posizione != 3:
                    accordo(traccia, radice_accordo, terza, inizio, strumento_accompagnamento, durata=1)
                aggiungi_voci(prima_voce, seconda_voce, i, inizio, radice_accordo,
                              terza, [(n - grado) % 12 for n in melodia], opzioni, strumenti_voci, battiti_blocco=1)
                inizio += 1

            continue
        terza = 4 if i < 2 else 3
        if i in (0, 2):
            accordo(traccia, radice, terza, inizio, strumento_accompagnamento, durata=3)
        else:
            for posizione, intervallo in enumerate((0, 7, terza)):
                aggiungi(traccia, radice + intervallo, inizio + posizione, 1, .30, strumento_accompagnamento)
        aggiungi_voci(prima_voce, seconda_voce, i, inizio, radice, terza, (terza, terza, 7), opzioni, strumenti_voci, battiti_blocco=3)
        inizio += 3
    lettori = [('Accompagnamento', traccia)]
    if numero_voci >= 1:
        lettori.extend([
            ('Melodia 1\u00aa voce', prima_voce),
            ('Accompagnamento con melodia 1\u00aa voce', traccia + prima_voce),
        ])
    if numero_voci == 2:
        lettori.extend([
            ('Melodia 2\u00aa voce', seconda_voce),
            ('Accompagnamento con melodia 2\u00aa voce', traccia + seconda_voce),
            ('Melodia 1\u00aa e 2\u00aa voce', prima_voce + seconda_voce),
            ('Accompagnamento, 1\u00aa voce e 2\u00aa voce',
             traccia + prima_voce + seconda_voce),
        ])
    scala = max(1.0, max(np.max(np.abs(segmento)) for _, segmento in lettori))

    return secondi_totali, [(titolo, segmento / scala) for titolo, segmento in lettori]


def wav(segmento):
    buffer = io.BytesIO()
    with wave.open(buffer, 'wb') as file:
        file.setparams((1, 2, fs, 0, 'NONE', 'not compressed'))
        file.writeframes(np.round(segmento * 32767).astype('<i2').tobytes())
    return buffer.getvalue()


st.set_page_config(page_title="Teoria musicale", page_icon="\U0001f3b5")
st.title("Teoria musicale")
st.subheader("Accompagnamento")
strumenti = ("Pianoforte", "Chitarra", "Sax")
strumento_accompagnamento = st.selectbox("Strumento accompagnamento", strumenti)
radice = st.radio("Nota di partenza", (0, 2, 4, 5, 7, 9, 11),
                  format_func=nomi.__getitem__, horizontal=True)
blocchi = [i for i, titolo in enumerate(etichette) if st.checkbox(titolo, value=True)]

def scegli_movimenti(voce, blocchi):
    with st.expander(f"Movimenti della {voce} voce", expanded=True):
        return tuple(
            i for i, titolo in enumerate(etichette)
            if st.checkbox(titolo, value=i == 4, key=f"{voce}-{i}", disabled=i not in blocchi)
            and i in blocchi
        )


preset = st.selectbox("Giro di accordi", tuple(GIRI)) if 4 in blocchi else "Classico"

st.subheader("Melodia")
numero_voci = st.radio("Voci", (0, 1, 2), index=1, horizontal=True)
ottave = {"Superiore": 12, "Centrale": 0, "Inferiore": -12}
movimenti_prima = movimenti_seconda = ()
ottava_prima, ottava_seconda = 0, 12
battiti_seconda, movimento = "Tutti", "Insieme alla prima"
strumento_prima, strumento_seconda = strumenti[1:]
if blocchi and numero_voci:
    strumento_prima = st.selectbox("Strumento prima voce", strumenti, index=1)
    movimenti_prima = scegli_movimenti("prima", blocchi)
    ottava_prima = ottave[st.radio("Ottava prima voce", tuple(ottave), index=1, horizontal=True)]
if blocchi and numero_voci == 2:
    strumento_seconda = st.selectbox("Strumento seconda voce", strumenti, index=2)
    movimenti_seconda = scegli_movimenti("seconda", blocchi)
    battiti_seconda = st.radio("Battiti", ("Tutti", "Terzo"), horizontal=True)
    movimento = st.radio("Movimento", ("Insieme alla prima", "Tiene la nota", "Contrappunto"))
    ottava_seconda = ottave[st.radio("Ottava seconda voce", tuple(ottave), horizontal=True)]
if st.button("Genera audio", type="primary", disabled=not blocchi):
    opzioni_voci = (numero_voci, movimenti_prima, ottava_prima, movimenti_seconda,
                    battiti_seconda, movimento, ottava_seconda)
    strumenti_tracce = (strumento_accompagnamento, strumento_prima, strumento_seconda)
    durata, lettori = genera_audio(radice, blocchi, opzioni_voci, strumenti_tracce, preset)
    st.write(f"{nomi[radice]} \u00b7 {durata} secondi")
    if 4 in blocchi:
        st.write(" \u2192 ".join(nomi[(radice + grado) % 12] + (" minore" if terza == 3 else "")
                            for grado, terza, *_ in GIRI[preset]))
    from base64 import b64encode
    from html import escape
    import streamlit.components.v1 as components

    colori = ("#39e75f", "#f1c40f", "#39e75f", "#f1c40f", "#3498db")
    led = "".join(
        f'<span style="--colore:{colori[blocco]}"></span>'
        for blocco in blocchi
        for _ in range(4 if blocco == 4 else 3)
    )
    schede = []
    for titolo, traccia in lettori:
        sorgente = b64encode(wav(traccia)).decode("ascii")
        schede.append(
            f'<section><strong>{escape(titolo)}</strong>'
            f'<audio controls preload="metadata" aria-label="{escape(titolo)}" '
            f'src="data:audio/wav;base64,{sorgente}"></audio>'
            f'<div class="led" aria-hidden="true">{led}</div></section>'
        )
    components.html(
        """
        <style>
          body { margin: 0; font: 15px system-ui, sans-serif; color: #f3f4f6; }
          section { margin-bottom: 8px; padding: 10px 12px; border-radius: 8px;
                    background: #24262c; }
          strong { display: block; line-height: 20px; }
          audio { display: block; width: 100%; height: 44px; margin: 4px 0 6px; }
          .led { display: flex; gap: 4px; }
          .led span { flex: 1; height: 12px; border-radius: 2px; background: #494c54; }
          .led .acceso { background: var(--colore); }
        </style>
        """
        + "".join(schede)
        + """
        <script>
          const lettori = [...document.querySelectorAll('audio')];
          for (const audio of lettori) {
            const led = audio.parentElement.querySelectorAll('.led span');
            function aggiorna() {
              led.forEach((segmento, indice) => {
                segmento.classList.toggle('acceso', !audio.ended && indice < audio.currentTime);
              });
            }
            audio.addEventListener('play', () => {
              lettori.forEach(altro => { if (altro !== audio) altro.pause(); });
              aggiorna();
            });
            for (const evento of ['timeupdate', 'seeked', 'pause', 'ended']) {
              audio.addEventListener(evento, aggiorna);
            }
          }
        </script>
        """,
        height=114 * len(lettori),
    )
