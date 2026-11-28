import io
import wave
import numpy as np
import streamlit as st

nomi = 'Do Do\u266f Re Mi\u266d Mi Fa Fa\u266f Sol La\u266d La Si\u266d Si'.split()
etichette = ['Accordo maggiore (3s)', 'Arpeggio maggiore (3x1s)', 'Accordo minore (3s)',
             'Arpeggio minore (3x1s)', 'Giro di 4 accordi con melodia(4x1s)']


fs = 22050
battito = round(fs * 1.0)  # Ogni battito dura esattamente 1.0 secondo
giro = [(0, 4, (4, 4, 7)), (7, 4, (2, 7, 2)),
        (9, 3, (0, 4, 0)), (5, 4, (9, 5, 0))]

def aggiungi(traccia, n, inizio, durata, volume, strumento, ottava=0):
    hz = 440 * 2 ** ((60 + n % 12 + ottava - 69) / 12)
    t = np.arange(durata * battito) / fs
    fase = 2 * np.pi * hz * t
    residuo = t[-1] - t

    if strumento == "Pianoforte":
        onda = (np.sin(fase) + .23 * np.sin(fase * 1.002)
                + .34 * np.sin(2.003 * fase) * np.exp(-2.8 * t)
                + .17 * np.sin(3.009 * fase) * np.exp(-5 * t))
        inviluppo = np.clip(t / .008, 0, 1) * np.exp(-1.25 * t)
    elif strumento == "Chitarra":
        onda = (np.sin(fase) + .52 * np.sin(2 * fase) * np.exp(-2.2 * t)
                + .24 * np.sin(3 * fase) * np.exp(-4 * t)
                + .18 * np.sin(5 * fase) * np.exp(-8 * t))
        inviluppo = np.clip(t / .004, 0, 1) * np.exp(-2.15 * t)
    else:
        fase += .43 * np.sin(2 * np.pi * 5.2 * t) * np.clip((t - .12) / .3, 0, 1)
        onda = (np.sin(fase) + .57 * np.sin(2 * fase) + .29 * np.sin(3 * fase)
                + .16 * np.sin(4 * fase) + .10 * np.sin(5 * fase)) / 1.45
        inviluppo = np.clip(t / .065, 0, 1) * (.88 + .12 * np.sin(2 * np.pi * 2 * t))

    inviluppo *= np.clip(residuo / .12, 0, 1)
    offset = inizio * battito
    traccia[offset:offset + len(t)] += volume * inviluppo * onda


def accordo(traccia, radice, terza, inizio, strumento, durata=3):
    for intervallo in (0, terza, 7):
        aggiungi(traccia, radice + intervallo, inizio, durata, .16, strumento)

def aggiungi_voci(prima_voce, seconda_voce, blocco, inizio, radice, terza, melodia, opzioni, strumenti_voci, battiti_blocco=3):
    numero_voci, ingresso_prima, ottava_prima, ingresso_seconda, battiti_seconda, movimento, ottava_seconda = opzioni
    strumento_prima, strumento_seconda = strumenti_voci
    note_prima = [(radice + n) % 12 for n in melodia]
    prima_attiva = numero_voci >= 1 and blocco >= ingresso_prima
    if prima_attiva:
        if battiti_blocco == 1:
            # Nel giro di accordi, la melodia ha 1 sola nota per accordo (anzich\u00e9 3)
            aggiungi(prima_voce, note_prima[0], inizio, 1, .36, strumento_prima, ottava=ottava_prima)
        else:
            for posizione, n in enumerate(note_prima):
                aggiungi(prima_voce, n, inizio + posizione, 1, .36, strumento_prima, ottava=ottava_prima)

    if numero_voci != 2 or blocco < ingresso_seconda:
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

def genera_audio(radice, blocchi, opzioni, strumenti_tracce):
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
            for grado, terza, melodia in giro:
                radice_accordo = radice + grado
                # Ogni accordo nel giro dura esattamente 1 secondo (1 battito)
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

st.subheader("Melodia")
numero_voci = st.radio("Voci", (0, 1, 2), index=1, horizontal=True)
ottave = {"Superiore": 12, "Centrale": 0, "Inferiore": -12}
ingresso_prima = ingresso_seconda = 0
ottava_prima, ottava_seconda = 0, 12
battiti_seconda, movimento = "Tutti", "Insieme alla prima"
strumento_prima, strumento_seconda = strumenti[1:]
if blocchi and numero_voci:
    strumento_prima = st.selectbox("Strumento prima voce", strumenti, index=1)
    ingresso_prima = st.selectbox("Entra da (prima voce)", blocchi,
                                  index=len(blocchi)-1, format_func=etichette.__getitem__)
    ottava_prima = ottave[st.radio("Ottava prima voce", tuple(ottave), index=1, horizontal=True)]
if blocchi and numero_voci == 2:
    strumento_seconda = st.selectbox("Strumento seconda voce", strumenti, index=2)
    ingresso_seconda = st.selectbox("Entra da (seconda voce)", blocchi,
                                    index=len(blocchi)-1, format_func=etichette.__getitem__)
    battiti_seconda = st.radio("Battiti", ("Tutti", "Terzo"), horizontal=True)
    movimento = st.radio("Movimento", ("Insieme alla prima", "Tiene la nota", "Contrappunto"))
    ottava_seconda = ottave[st.radio("Ottava seconda voce", tuple(ottave), horizontal=True)]
if st.button("Genera audio", type="primary", disabled=not blocchi):
    opzioni_voci = (numero_voci, ingresso_prima, ottava_prima, ingresso_seconda,
                    battiti_seconda, movimento, ottava_seconda)
    strumenti_tracce = (strumento_accompagnamento, strumento_prima, strumento_seconda)
    durata, lettori = genera_audio(radice, blocchi, opzioni_voci, strumenti_tracce)
    st.write(f"{nomi[radice]} \u00b7 {durata} secondi")
    if 4 in blocchi:
        st.write(" \u2192 ".join(nomi[(radice + grado) % 12] + (" minore" if terza == 3 else "")
                            for grado, terza, _ in giro))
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
