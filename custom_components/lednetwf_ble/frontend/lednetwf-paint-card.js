/*
 * LEDnetWF paint card: paint the LEDs of a light one by one,
 * like the Smear page of the vendor app.
 *
 *   type: custom:lednetwf-paint-card
 *   entity: light.my_lamp     # required, a LEDnetWF BLE light
 *   title: My lamp            # optional, defaults to the light's name
 *   columns: 10               # optional, LEDs per row; default: fit about half the screen height
 *   serpentine: true          # optional, every other row right to left, as the app draws
 *   show_numbers: false       # optional, LED numbers on the grid
 *   language: pl              # optional, en, de, es, fr, pl or pt; default: the Home Assistant language
 *   groups:                   # optional, name the stretches the LEDs run along
 *     - name: Front eave
 *       from: 36
 *       to: 45
 *
 * A group's LEDs start a new row under its name, so the grid follows the
 * building rather than one long run of numbers. The Groups button turns the
 * headings off again. LEDs outside every group keep their place, in a block of
 * their own. Overlapping ranges are trimmed to the group that starts first.
 *
 * The canvas has to claim every touch to paint, which stops the page scrolling
 * past the card on a phone. The Lock button hands vertical swipes back to the
 * page and paints nothing until it is pressed again.
 *
 * The integration serves and loads this file. It keeps the picture (the lamp
 * cannot report it) and sends it to the light: see paint_api.py.
 *
 * Effects are a whole-light mode rather than a per-LED one, so the card does
 * not choose them: tapping the card title opens the more-info dialog, where
 * Home Assistant's own effect list lives. While an effect runs the card says
 * so and offers "Show the picture", which sends the picture again.
 *
 * The Pattern tab shows the picture as a pattern string (made by the
 * integration, pattern.py), copies it, and applies a pasted one. The same
 * string works in the lednetwf_ble.set_paint_pattern action.
 */

const CARD_TYPE = "lednetwf-paint-card";
const WS_SUBSCRIBE = "lednetwf_ble/paint/subscribe";
const WS_UPDATE = "lednetwf_ble/paint/update";
const SEND_DELAY_MS = 80;
const MIN_AUTO_COLUMNS = 10;  // the vendor app draws 10 per row
const GRID_SCREEN_SHARE = 0.55;  // automatic columns keep the grid within this share of the screen height
// Touch arbitration. The canvas is always touch-action: pan-y, so a swipe down
// scrolls the dashboard unless the card claims the gesture. iOS commits a touch
// to scrolling at the FIRST touchmove, not at touchdown, so that one event is
// where the decision has to be made and preventDefault() still counts there
// (WebKit PR #2785 added layout tests for exactly this). Issue #190.
const HOLD_TO_PAINT_MS = 250;    // hold still this long and the stroke paints
const TOUCH_NOISE_PX = 5;        // below this the finger is still: a sensitive screen
                                 // sends touchmove events for a finger that has not
                                 // moved, and deciding on one would cancel the hold
const SIDEWAYS_PX = 5;           // a stroke at least this far across...
const SIDEWAYS_RATIO = 2;        // ...and this many times further across than down, paints
const DEFAULT_MOTION = { name: "still", reverse: false, density: 80, speed: 100 };
const STAR_MOTIONS = ["twinkling_stars_strobe", "twinkling_stars_flicker", "twinkling_stars_breathe",
  "stars_appear", "stars_fade"];

const PRESETS = [
  [0, 100, 100], [30, 100, 100], [60, 100, 100], [120, 100, 100], [180, 100, 100],
  [240, 100, 100], [270, 100, 100], [300, 100, 100], [0, 0, 100],
];

const STRINGS = {
  en: {
    brush: "Brush", eraser: "Eraser", picker: "Picker", fill: "Fill", clear: "Clear",
    send_all: "Send all", hue: "Hue", saturation: "Saturation", brightness: "Brightness",
    presets: "Colours", used: "In the picture", lit: "{lit} of {count} LEDs lit",
    sending: "Sending…", send_failed: "Not sent: {error}", no_entity: "Set an entity in the card options.",
    not_found: "{entity} is not a LEDnetWF BLE light.",
    not_ready: "Home Assistant has not set up the light yet, because it has not seen it over Bluetooth. The light takes one connection at a time: close other apps that are connected to it. The card retries by itself.",
    not_supported: "This light cannot paint single LEDs.",
    waiting: "Waiting for the LED count from the light…", unavailable: "The light is unavailable.",
    confirm_clear: "Turn every LED off?",
    help: "Tap or drag to paint. Tapping an LED that already has the brush colour turns it off. Right mouse button: eraser.",
    colour: "Colour", motion: "Motion", direction: "Direction", density: "Density", speed: "Speed", shift: "Shift picture",
    effects: "Effects", effect: "Effect", choose_effect: "Choose an effect…", show_picture: "Show the picture",
    open_settings: "Light settings, effects and history",
    open_help: "Tap the light's name for its settings, effects and history.",
    effect_on: "Effect: {effect}", no_effects: "This light has no effects.",
    effects_help: "The lamp plays an effect instead of the picture. Painting or Show the picture brings the picture back.",
    pattern: "Pattern", pattern_current: "This picture as a pattern", copy_pattern: "Copy pattern", copied: "Copied",
    copy_failed: "Could not copy: select the text and copy it by hand.", pattern_paste: "Paste a pattern", apply_pattern: "Apply",
    pattern_help: "One colour per LED from LED 1, such as #FF0000*15, #0000FF*45. off or - turns an LED off. Apply replaces the whole picture.", automation: "For an automation", copy_automation: "Copy automation",
    lock: "Lock", locked: "Locked", groups: "Groups",
    lock_help: "Locked: swipe to scroll the page. Nothing is painted.",
    paint_help: "Hold still a moment to paint, or swipe across the grid. A swipe up or down scrolls the page.",
    motions: {
      still: "No motion", flowing_water: "Flowing water", twinkling_stars_strobe: "Twinkling stars: strobe",
      twinkling_stars_flicker: "Twinkling stars: flicker", twinkling_stars_breathe: "Twinkling stars: breathe",
      stars_appear: "Stars appear", stars_fade: "Stars fade", accumulation: "Accumulation",
      stream: "Stream", strobe: "Strobe", jump: "Jump", running: "Running", twinkly: "Twinkle",
    },
  },
  pl: {
    brush: "Pędzel", eraser: "Gumka", picker: "Pipeta", fill: "Wypełnij", clear: "Wyczyść",
    send_all: "Wyślij całość", hue: "Barwa", saturation: "Nasycenie", brightness: "Jasność",
    presets: "Kolory", used: "W rysunku", lit: "Świeci {lit} z {count} diod",
    sending: "Wysyłanie…", send_failed: "Nie wysłano: {error}", no_entity: "Wybierz encję w opcjach karty.",
    not_found: "{entity} nie jest lampą LEDnetWF BLE.",
    not_ready: "Home Assistant jeszcze nie uruchomił lampy, bo nie widzi jej przez Bluetooth. Lampa przyjmuje jedno połączenie naraz: zamknij inne aplikacje połączone z lampą. Karta spróbuje ponownie sama.",
    not_supported: "Ta lampa nie umie malować pojedynczych diod.",
    waiting: "Czekam na liczbę diod z lampy…", unavailable: "Lampa jest niedostępna.",
    confirm_clear: "Zgasić wszystkie diody?",
    help: "Dotknij lub przeciągnij, aby malować. Dotknięcie diody w kolorze pędzla gasi ją. Prawy przycisk myszy: gumka.",
    colour: "Kolor", motion: "Ruch", direction: "Kierunek", density: "Gęstość", speed: "Prędkość", shift: "Przesuń rysunek",
    effects: "Efekty", effect: "Efekt", choose_effect: "Wybierz efekt…", show_picture: "Pokaż rysunek",
    open_settings: "Ustawienia lampy, efekty i historia",
    open_help: "Dotknij nazwy lampy, aby otworzyć jej ustawienia, efekty i historię.",
    effect_on: "Efekt: {effect}", no_effects: "Ta lampa nie ma efektów.",
    effects_help: "Lampa gra efekt zamiast rysunku. Malowanie albo Pokaż rysunek przywraca rysunek.",
    pattern: "Wzór", pattern_current: "Ten rysunek jako wzór", copy_pattern: "Kopiuj wzór", copied: "Skopiowano",
    copy_failed: "Nie udało się skopiować: zaznacz tekst i skopiuj go ręcznie.", pattern_paste: "Wklej wzór", apply_pattern: "Zastosuj",
    pattern_help: "Jeden kolor na diodę od diody 1, np. #FF0000*15, #0000FF*45. off lub - gasi diodę. Zastosuj zastępuje cały rysunek.", automation: "Do automatyzacji", copy_automation: "Kopiuj automatyzację",
    lock: "Blokada", locked: "Zablokowane", groups: "Grupy",
    lock_help: "Zablokowane: przesuń, aby przewinąć stronę. Nic nie jest malowane.",
    paint_help: "Przytrzymaj chwilę, aby malować, lub przesuń w poprzek siatki. Przesunięcie w górę lub w dół przewija stronę.",
    motions: {
      still: "Bez ruchu", flowing_water: "Płynąca woda", twinkling_stars_strobe: "Migoczące gwiazdy: stroboskop",
      twinkling_stars_flicker: "Migoczące gwiazdy: migotanie", twinkling_stars_breathe: "Migoczące gwiazdy: oddychanie",
      stars_appear: "Gwiazdy się pojawiają", stars_fade: "Gwiazdy gasną", accumulation: "Akumulacja",
      stream: "Strumień", strobe: "Stroboskop", jump: "Skok", running: "Bieg", twinkly: "Migotanie",
    },
  },
  de: {
    brush: "Pinsel", eraser: "Radierer", picker: "Pipette", fill: "Füllen", clear: "Leeren",
    send_all: "Alles senden", hue: "Farbton", saturation: "Sättigung", brightness: "Helligkeit",
    presets: "Farben", used: "Im Bild", lit: "{lit} von {count} LEDs leuchten",
    sending: "Wird gesendet…", send_failed: "Nicht gesendet: {error}", no_entity: "In den Kartenoptionen eine Entität festlegen.",
    not_found: "{entity} ist keine LEDnetWF-BLE-Leuchte.",
    not_ready: "Home Assistant hat die Leuchte noch nicht eingerichtet, weil es sie noch nicht über Bluetooth gesehen hat. Die Leuchte nimmt nur eine Verbindung gleichzeitig an: Andere Apps schließen, die mit der Leuchte verbunden sind. Die Karte versucht es selbst erneut.",
    not_supported: "Diese Leuchte kann keine einzelnen LEDs einfärben.",
    waiting: "Warte auf die LED-Anzahl der Leuchte…", unavailable: "Die Leuchte ist nicht verfügbar.",
    confirm_clear: "Alle LEDs ausschalten?",
    help: "Zum Malen tippen oder ziehen. Tippen auf eine LED, die schon die Pinselfarbe hat, schaltet die LED aus. Rechte Maustaste: Radierer.",
    colour: "Farbe", motion: "Bewegung", direction: "Richtung", density: "Dichte", speed: "Geschwindigkeit", shift: "Bild verschieben",
    effects: "Effekte", effect: "Effekt", choose_effect: "Effekt wählen…", show_picture: "Bild anzeigen",
    open_settings: "Einstellungen, Effekte und Verlauf der Leuchte",
    open_help: "Für Einstellungen, Effekte und Verlauf auf den Namen der Leuchte tippen.",
    effect_on: "Effekt: {effect}", no_effects: "Diese Leuchte hat keine Effekte.",
    effects_help: "Die Leuchte spielt einen Effekt statt des Bilds. Malen oder Bild anzeigen holt das Bild zurück.",
    pattern: "Muster", pattern_current: "Dieses Bild als Muster", copy_pattern: "Muster kopieren", copied: "Kopiert",
    copy_failed: "Kopieren fehlgeschlagen: Den Text markieren und von Hand kopieren.", pattern_paste: "Muster einfügen", apply_pattern: "Anwenden",
    pattern_help: "Eine Farbe pro LED ab LED 1, etwa #FF0000*15, #0000FF*45. off oder - schaltet eine LED aus. Anwenden ersetzt das ganze Bild.", automation: "Für eine Automatisierung", copy_automation: "Automatisierung kopieren",
    lock: "Sperren", locked: "Gesperrt", groups: "Gruppen",
    lock_help: "Gesperrt: Wischen scrollt die Seite. Es wird nichts gemalt.",
    paint_help: "Kurz gedrückt halten zum Malen, oder quer über das Raster wischen. Wischen nach oben oder unten scrollt die Seite.",
    motions: {
      still: "Keine Bewegung", flowing_water: "Fließendes Wasser", twinkling_stars_strobe: "Funkelnde Sterne: Stroboskop",
      twinkling_stars_flicker: "Funkelnde Sterne: Flackern", twinkling_stars_breathe: "Funkelnde Sterne: Atmen",
      stars_appear: "Sterne erscheinen", stars_fade: "Sterne verblassen", accumulation: "Ansammlung",
      stream: "Strömen", strobe: "Stroboskop", jump: "Springen", running: "Lauflicht", twinkly: "Funkeln",
    },
  },
  es: {
    brush: "Pincel", eraser: "Borrador", picker: "Cuentagotas", fill: "Rellenar", clear: "Limpiar",
    send_all: "Enviar todo", hue: "Tono", saturation: "Saturación", brightness: "Brillo",
    presets: "Colores", used: "En el dibujo", lit: "{lit} de {count} LEDs encendidos",
    sending: "Enviando…", send_failed: "No enviado: {error}", no_entity: "Elige una entidad en las opciones de la tarjeta.",
    not_found: "{entity} no es una luz LEDnetWF BLE.",
    not_ready: "Home Assistant aún no ha configurado la luz porque todavía no la ha visto por Bluetooth. La luz acepta una sola conexión a la vez: cierra otras apps conectadas a la luz. La tarjeta vuelve a intentarlo sola.",
    not_supported: "Esta luz no puede pintar LEDs sueltos.",
    waiting: "Esperando el número de LEDs de la luz…", unavailable: "La luz no está disponible.",
    confirm_clear: "¿Apagar todos los LEDs?",
    help: "Toca o arrastra para pintar. Tocar un LED que ya tiene el color del pincel lo apaga. Botón derecho del ratón: borrador.",
    colour: "Color", motion: "Movimiento", direction: "Dirección", density: "Densidad", speed: "Velocidad", shift: "Desplazar dibujo",
    effects: "Efectos", effect: "Efecto", choose_effect: "Elige un efecto…", show_picture: "Mostrar el dibujo",
    open_settings: "Ajustes de la luz, efectos e historial",
    open_help: "Toca el nombre de la luz para ver sus ajustes, efectos e historial.",
    effect_on: "Efecto: {effect}", no_effects: "Esta luz no tiene efectos.",
    effects_help: "La luz reproduce un efecto en lugar del dibujo. Pintar o Mostrar el dibujo recupera el dibujo.",
    pattern: "Patrón", pattern_current: "Este dibujo como patrón", copy_pattern: "Copiar patrón", copied: "Copiado",
    copy_failed: "No se pudo copiar: selecciona el texto y cópialo a mano.", pattern_paste: "Pega un patrón", apply_pattern: "Aplicar",
    pattern_help: "Un color por LED desde el LED 1, por ejemplo #FF0000*15, #0000FF*45. off o - apaga un LED. Aplicar reemplaza todo el dibujo.", automation: "Para una automatización", copy_automation: "Copiar automatización",
    lock: "Bloquear", locked: "Bloqueado", groups: "Grupos",
    lock_help: "Bloqueado: desliza para desplazar la página. No se pinta nada.",
    paint_help: "Mantén pulsado un momento para pintar, o desliza a lo ancho de la cuadrícula. Deslizar arriba o abajo desplaza la página.",
    motions: {
      still: "Sin movimiento", flowing_water: "Agua que fluye", twinkling_stars_strobe: "Estrellas centelleantes: estroboscopio",
      twinkling_stars_flicker: "Estrellas centelleantes: parpadeo", twinkling_stars_breathe: "Estrellas centelleantes: respiración",
      stars_appear: "Estrellas que aparecen", stars_fade: "Estrellas que se desvanecen", accumulation: "Acumulación",
      stream: "Flujo", strobe: "Estroboscopio", jump: "Salto", running: "Carrera", twinkly: "Centelleo",
    },
  },
  fr: {
    brush: "Pinceau", eraser: "Gomme", picker: "Pipette", fill: "Remplir", clear: "Tout effacer",
    send_all: "Tout envoyer", hue: "Teinte", saturation: "Saturation", brightness: "Luminosité",
    presets: "Couleurs", used: "Dans le dessin", lit: "{lit} LEDs allumées sur {count}",
    sending: "Envoi…", send_failed: "Non envoyé : {error}", no_entity: "Choisissez une entité dans les options de la carte.",
    not_found: "{entity} n'est pas une lumière LEDnetWF BLE.",
    not_ready: "Home Assistant n'a pas encore configuré la lumière, car il ne l'a pas encore vue en Bluetooth. La lumière n'accepte qu'une connexion à la fois : fermez les autres applis connectées à la lumière. La carte réessaie d'elle-même.",
    not_supported: "Cette lumière ne peut pas peindre les LEDs une à une.",
    waiting: "En attente du nombre de LEDs de la lumière…", unavailable: "La lumière est indisponible.",
    confirm_clear: "Éteindre toutes les LEDs ?",
    help: "Touchez ou glissez pour peindre. Toucher une LED qui a déjà la couleur du pinceau l'éteint. Bouton droit de la souris : gomme.",
    colour: "Couleur", motion: "Mouvement", direction: "Sens", density: "Densité", speed: "Vitesse", shift: "Décaler le dessin",
    effects: "Effets", effect: "Effet", choose_effect: "Choisir un effet…", show_picture: "Afficher le dessin",
    open_settings: "Réglages de la lampe, effets et historique",
    open_help: "Touchez le nom de la lampe pour ses réglages, ses effets et son historique.",
    effect_on: "Effet : {effect}", no_effects: "Cette lumière n'a pas d'effets.",
    effects_help: "La lumière joue un effet à la place du dessin. Peindre ou Afficher le dessin fait revenir le dessin.",
    pattern: "Motif", pattern_current: "Ce dessin sous forme de motif", copy_pattern: "Copier le motif", copied: "Copié",
    copy_failed: "Copie impossible : sélectionnez le texte et copiez-le à la main.", pattern_paste: "Collez un motif", apply_pattern: "Appliquer",
    pattern_help: "Une couleur par LED à partir de la LED 1, par exemple #FF0000*15, #0000FF*45. off ou - éteint une LED. Appliquer remplace tout le dessin.", automation: "Pour une automatisation", copy_automation: "Copier l'automatisation",
    lock: "Verrouiller", locked: "Verrouillé", groups: "Groupes",
    lock_help: "Verrouillé : faites glisser pour faire défiler la page. Rien n'est peint.",
    paint_help: "Maintenez un instant pour peindre, ou faites glisser en travers de la grille. Un glissement vers le haut ou le bas fait défiler la page.",
    motions: {
      still: "Aucun mouvement", flowing_water: "Eau qui coule", twinkling_stars_strobe: "Étoiles scintillantes : stroboscope",
      twinkling_stars_flicker: "Étoiles scintillantes : vacillement", twinkling_stars_breathe: "Étoiles scintillantes : respiration",
      stars_appear: "Étoiles qui apparaissent", stars_fade: "Étoiles qui s'estompent", accumulation: "Accumulation",
      stream: "Flux", strobe: "Stroboscope", jump: "Saut", running: "Défilement", twinkly: "Scintillement",
    },
  },
  pt: {
    brush: "Pincel", eraser: "Borracha", picker: "Conta-gotas", fill: "Preencher", clear: "Limpar",
    send_all: "Enviar tudo", hue: "Tonalidade", saturation: "Saturação", brightness: "Brilho",
    presets: "Cores", used: "No desenho", lit: "{lit} de {count} LEDs acesos",
    sending: "A enviar…", send_failed: "Não enviado: {error}", no_entity: "Defina uma entidade nas opções do cartão.",
    not_found: "{entity} não é uma luz LEDnetWF BLE.",
    not_ready: "O Home Assistant ainda não configurou a luz, porque ainda não a viu por Bluetooth. A luz aceita uma ligação de cada vez: feche outras apps ligadas à luz. O cartão volta a tentar sozinho.",
    not_supported: "Esta luz não consegue pintar LEDs individuais.",
    waiting: "A aguardar o número de LEDs da luz…", unavailable: "A luz está indisponível.",
    confirm_clear: "Desligar todos os LEDs?",
    help: "Toque ou arraste para pintar. Tocar num LED que já tem a cor do pincel desliga o LED. Botão direito do rato: borracha.",
    colour: "Cor", motion: "Movimento", direction: "Sentido", density: "Densidade", speed: "Velocidade", shift: "Deslocar desenho",
    effects: "Efeitos", effect: "Efeito", choose_effect: "Escolha um efeito…", show_picture: "Mostrar o desenho",
    open_settings: "Definições da luz, efeitos e histórico",
    open_help: "Toque no nome da luz para ver as definições, os efeitos e o histórico.",
    effect_on: "Efeito: {effect}", no_effects: "Esta luz não tem efeitos.",
    effects_help: "A luz reproduz um efeito em vez do desenho. Pintar ou Mostrar o desenho repõe o desenho.",
    pattern: "Padrão", pattern_current: "Este desenho como padrão", copy_pattern: "Copiar padrão", copied: "Copiado",
    copy_failed: "Não foi possível copiar: selecione o texto e copie-o à mão.", pattern_paste: "Cole um padrão", apply_pattern: "Aplicar",
    pattern_help: "Uma cor por LED a partir do LED 1, por exemplo #FF0000*15, #0000FF*45. off ou - desliga um LED. Aplicar substitui todo o desenho.", automation: "Para uma automação", copy_automation: "Copiar automação",
    lock: "Bloquear", locked: "Bloqueado", groups: "Grupos",
    lock_help: "Bloqueado: deslize para percorrer a página. Nada é pintado.",
    paint_help: "Mantenha premido um momento para pintar, ou deslize ao longo da grelha. Deslizar para cima ou para baixo percorre a página.",
    motions: {
      still: "Sem movimento", flowing_water: "Água corrente", twinkling_stars_strobe: "Estrelas cintilantes: estroboscópio",
      twinkling_stars_flicker: "Estrelas cintilantes: tremeluzir", twinkling_stars_breathe: "Estrelas cintilantes: respiração",
      stars_appear: "Estrelas a aparecer", stars_fade: "Estrelas a desvanecer", accumulation: "Acumulação",
      stream: "Fluxo", strobe: "Estroboscópio", jump: "Salto", running: "Corrida", twinkly: "Cintilação",
    },
  },
};

function hsvToRgb(h, s, v) {
  s /= 100; v /= 100;
  const f = (n) => {
    const k = (n + h / 60) % 6;
    return Math.round(255 * (v - v * s * Math.max(0, Math.min(k, 4 - k, 1))));
  };
  return [f(5), f(3), f(1)];
}

function css(colour) {
  const [r, g, b] = hsvToRgb(...colour);
  return `rgb(${r}, ${g}, ${b})`;
}

const sameColour = (a, b) => !!a && !!b && a[0] === b[0] && a[1] === b[1] && a[2] === b[2];

// Only touch screens ever had the scrolling problem: a mouse is unaffected by
// touch-action. So the card starts locked on a touch device, where the page
// then scrolls without anyone having to find the button first, and unlocked
// with a mouse, where painting has always worked straight away.
function touchFirst() {
  try {
    return !!(window.matchMedia && window.matchMedia("(hover: none) and (pointer: coarse)").matches);
  } catch (err) {
    return false;   // no matchMedia: assume a mouse, which is the old behaviour
  }
}

class LednetwfPaintCard extends HTMLElement {
  constructor() {
    super();
    this._pixels = new Map();   // picture from the integration: led -> [h, s, v]
    this._pending = new Map();  // changes not sent yet: led -> [h, s, v] | null
    this._inflight = new Map(); // changes being sent
    this._ledCount = 0;
    this._supported = true;
    this._locked = touchFirst();   // locked: swipes scroll the page, nothing is painted
    this._groupsOn = true;  // group headings, when the config has any groups
    this._brush = [0, 100, 100];
    this._motion = { ...DEFAULT_MOTION };
    this._motions = Object.keys(STRINGS.en.motions);
    this._directional = ["accumulation", "flowing_water"];
    this._usesDensity = true;
    this._pattern = null;  // the picture as a pattern string, from the integration
    this._motionSending = 0;
    this._tab = "colour";
    this._tool = "brush";
    this._error = "";
    this._loadError = "";
    this._drag = null;
    this._timer = null;
    this._unsub = null;
    this._subscribedTo = null;
    this._subRequest = 0;
    this.attachShadow({ mode: "open" });
  }

  // ----- Lovelace API -----

  setConfig(config) {
    if (!config || typeof config !== "object") throw new Error("Invalid configuration");
    this._config = { ...config };
    this._layoutKey = null;   // columns, serpentine and groups all come from here
    if (this._root) this._render();
  }

  set hass(hass) {
    const first = !this._hass;
    const oldState = this._hass && this._config && this._hass.states[this._config.entity];
    this._hass = hass;
    if (!this._root) this._build();
    if (this._config && this._config.entity !== this._subscribedTo) this._subscribe();
    else if (this._loadErrorCode === "not_ready" && this._config && hass.states[this._config.entity] !== oldState) {
      // The light may have been set up since: try again when its state changes.
      this._subscribe();
    }
    if (first) this._render();
    else {
      this._updateHeader();
      this._renderEffects();
    }
  }

  getCardSize() {
    const rows = this._ledCount
      ? this._layout().rows.length
      : Math.ceil(40 / this._columns());
    return 4 + Math.ceil(rows / 2);
  }

  static getConfigForm() {
    return {
      schema: [
        { name: "entity", required: true, selector: { entity: { domain: "light", integration: "lednetwf_ble" } } },
        { name: "title", selector: { text: {} } },
        { name: "columns", selector: { number: { min: 1, max: 100, mode: "box" } } },
        { name: "serpentine", selector: { boolean: {} } },
        { name: "show_numbers", selector: { boolean: {} } },
        { name: "language", selector: { select: { options: ["en", "de", "es", "fr", "pl", "pt"] } } },
        { name: "groups", selector: { object: {} } },
      ],
      computeLabel: (schema) => ({
        columns: "LEDs per row", serpentine: "Every other row right to left", show_numbers: "Show LED numbers",
        language: "Card language (empty: Home Assistant's)",
        groups: "Groups: a list of name, from and to",
      })[schema.name],
    };
  }

  static getStubConfig(hass) {
    const entity = Object.keys(hass.states).find(
      (id) => id.startsWith("light.") && hass.states[id].attributes.led_count !== undefined,
    );
    return { entity: entity || "" };
  }

  connectedCallback() {
    // _subscribedTo is set from the start of _subscribe(), so a subscription
    // still on its way is not started a second time.
    if (this._hass && this._config && !this._subscribedTo) this._subscribe();
    if (this._canvas && !this._resize) {
      this._resize = new ResizeObserver(() => this._draw());
      this._resize.observe(this._canvas);
    }
  }

  disconnectedCallback() {
    this._unsubscribe();
    if (this._resize) { this._resize.disconnect(); this._resize = null; }
  }

  // ----- websocket -----

  async _subscribe() {
    this._unsubscribe();
    // Changed by every later _subscribe() and _unsubscribe(): an answer that
    // comes after one of them is dropped, so no subscription is left open.
    const request = this._subRequest;
    const entity = this._config && this._config.entity;
    this._subscribedTo = entity;
    this._pixels = new Map();
    this._pending = new Map();
    this._loadError = "";
    if (!entity || !this._hass) { this._render(); return; }
    try {
      const unsub = await this._hass.connection.subscribeMessage(
        (msg) => { if (request === this._subRequest) this._onPicture(msg); },
        { type: WS_SUBSCRIBE, entity_id: entity },
      );
      if (request !== this._subRequest) { Promise.resolve(unsub()).catch(() => {}); return; }
      this._unsub = unsub;
    } catch (err) {
      if (request !== this._subRequest) return;
      const code = err && err.code;
      this._loadErrorCode = code;
      if (code === "not_found") this._loadError = this._t("not_found", { entity });
      else if (code === "not_ready") this._loadError = this._t("not_ready");
      else this._loadError = (err && err.message) || String(err);
      this._render();
    }
  }

  _unsubscribe() {
    this._subRequest += 1;
    if (this._unsub) {
      const unsub = this._unsub;
      this._unsub = null;
      Promise.resolve(unsub()).catch(() => {});
    }
    this._subscribedTo = null;
  }

  _onPicture(msg) {
    this._supported = msg.supported !== false;
    if (this._ledCount !== (msg.led_count || 0)) this._layoutKey = null;
    this._ledCount = msg.led_count || 0;
    this._pixels = new Map((msg.pixels || []).map(([led, h, s, v]) => [led, [h, s, v]]));
    if (Array.isArray(msg.motions)) this._motions = msg.motions;
    if (Array.isArray(msg.directional_motions)) this._directional = msg.directional_motions;
    this._usesDensity = msg.uses_density !== false;
    this._pattern = typeof msg.pattern === "string" ? msg.pattern : null;
    // Keep the local settings while a change of ours is on its way.
    if (msg.motion && !this._motionSending) this._motion = { ...DEFAULT_MOTION, ...msg.motion };
    this._render();
  }

  _send(extra = {}) {
    if (this._timer) { clearTimeout(this._timer); this._timer = null; }
    const pixels = [...this._pending].map(([led, c]) => (c ? [led, ...c] : [led, 0, 0, 0]));
    this._inflight = new Map([...this._inflight, ...this._pending]);
    this._pending = new Map();
    this._sending = (this._sending || 0) + 1;
    this._error = "";
    this._updateStatus();
    return this._hass.callWS({ type: WS_UPDATE, entity_id: this._config.entity, pixels, ...extra })
      .catch((err) => { this._error = (err && err.message) || String(err); })
      .finally(() => {
        this._sending -= 1;
        if (!this._sending) this._inflight = new Map();
        this._updateStatus();
        this._draw();
      });
  }

  _schedule() {
    if (!this._timer) this._timer = setTimeout(() => { this._timer = null; this._send(); }, SEND_DELAY_MS);
  }

  // ----- picture -----

  _colourOf(led) {
    if (this._pending.has(led)) return this._pending.get(led);
    if (this._inflight.has(led)) return this._inflight.get(led);
    return this._pixels.get(led) || null;
  }

  _set(led, colour) {
    if (sameColour(this._colourOf(led), colour) || (!colour && !this._colourOf(led))) return;
    this._pending.set(led, colour);
    this._schedule();
    this._draw();
  }

  _usedColours() {
    const seen = new Map();
    for (let led = 1; led <= this._ledCount; led++) {
      const c = this._colourOf(led);
      if (c) seen.set(c.join(","), c);
    }
    return [...seen.values()];
  }

  // ----- user actions -----

  _fill() {
    for (let led = 1; led <= this._ledCount; led++) this._set(led, [...this._brush]);
  }

  _clear() {
    if (!window.confirm(this._t("confirm_clear"))) return;
    for (let led = 1; led <= this._ledCount; led++) this._set(led, null);
  }

  _sendAll() {
    this._send({ full: true });
  }

  _applyPattern() {
    const text = this._root.querySelector(".pattern .paste").value.trim();
    if (!text) return;
    // The pattern replaces the whole picture: drop local changes not sent yet.
    if (this._timer) { clearTimeout(this._timer); this._timer = null; }
    this._pending = new Map();
    this._send({ pattern: text });
  }

  async _copy(field, note) {
    const text = field.value;
    note.textContent = "";
    let copied = false;
    try {
      if (navigator.clipboard && window.isSecureContext) {
        await navigator.clipboard.writeText(text);
        copied = true;
      }
    } catch (err) {
      copied = false;
    }
    if (!copied) {
      // No clipboard API (plain HTTP): select the text and try the old way.
      field.focus();
      field.select();
      try {
        copied = document.execCommand("copy");
      } catch (err) {
        copied = false;
      }
    }
    note.textContent = this._t(copied ? "copied" : "copy_failed");
    clearTimeout(this._copyTimer);
    this._copyTimer = setTimeout(() => { note.textContent = ""; }, copied ? 2000 : 8000);
  }

  _setMotion(changes) {
    this._motion = { ...this._motion, ...changes };
    this._motionSending += 1;
    this._renderMotion();
    this._send({ motion: changes }).finally(() => { this._motionSending -= 1; });
  }

  // Home Assistant's own more-info dialog, for the effect list and everything
  // else about the light that is not painting.
  _moreInfo() {
    if (!this._config || !this._config.entity) return;
    this.dispatchEvent(new CustomEvent("hass-more-info", {
      detail: { entityId: this._config.entity },
      bubbles: true,
      composed: true,
    }));
  }

  _shift(delta) {
    const count = this._ledCount;
    const colours = [];
    for (let led = 1; led <= count; led++) colours[led] = this._colourOf(led);
    for (let led = 1; led <= count; led++) {
      const from = ((((led - 1 - delta) % count) + count) % count) + 1;
      this._set(led, colours[from] ? [...colours[from]] : null);
    }
  }

  _setBrush(colour, render = true) {
    this._brush = [...colour];
    if (render) this._updateColour();
  }

  _ledAt(event) {
    const rect = this._canvas.getBoundingClientRect();
    const columns = this._columns();
    const cell = rect.width / columns;
    const col = Math.floor((event.clientX - rect.left) / cell);
    if (col < 0 || col >= columns) return null;
    const { rows } = this._layout();
    const { tops, headingHeight } = this._rowGeometry(cell);
    const y = event.clientY - rect.top;
    if (y < 0) return null;
    for (let index = 0; index < rows.length; index++) {
      const height = rows[index].type === "heading" ? headingHeight : cell;
      if (y >= tops[index] + height) continue;
      const row = rows[index];
      if (row.type !== "leds") return null;   // a heading paints nothing
      const position = row.flip ? columns - 1 - col : col;
      const led = row.leds[position];
      return led === undefined ? null : led;
    }
    return null;
  }

  _cellOf(led) {
    const cell = this._layout().cells.get(led);
    return cell ? [cell.row, cell.col] : null;
  }

  _serpentine() {
    return !this._config || this._config.serpentine !== false;
  }

  _setLocked(locked) {
    this._locked = !!locked;
    this._drag = null;
    this._updateModes();
  }

  // The toolbar state both toggles share.
  _updateModes() {
    const lock = this._root && this._root.querySelector('[data-action="lock"]');
    if (lock) {
      lock.classList.toggle("active", this._locked);
      lock.querySelector("ha-icon").setAttribute(
        "icon", this._locked ? "mdi:lock-outline" : "mdi:lock-open-variant-outline",
      );
      lock.querySelector("[data-text]").textContent = this._t(this._locked ? "locked" : "lock");
    }
    // Locked says what the lock does; unlocked on a touch screen says how to
    // paint, because hold-to-paint is not discoverable on its own (issue #190).
    const hint = this._root && this._root.querySelector(".lockhint");
    if (hint) {
      hint.textContent = this._t(this._locked ? "lock_help" : "paint_help");
      hint.hidden = !this._locked && !touchFirst();
    }
    if (this._canvas) this._canvas.classList.toggle("locked", this._locked);
    if (!this._locked) this._endTouch();
    const groups = this._root && this._root.querySelector('[data-action="groups"]');
    if (groups) {
      groups.hidden = !this._configuredGroups().length;
      groups.classList.toggle("active", this._groupsOn);
    }
  }

  // The groups from the card config, cleaned up: inside the strip, in order,
  // and trimmed so two ranges never claim the same LED.
  _configuredGroups() {
    const raw = this._config && this._config.groups;
    if (!Array.isArray(raw) || !this._ledCount) return [];
    const wanted = [];
    for (const item of raw) {
      if (!item || typeof item !== "object") continue;
      const from = Math.floor(Number(item.from));
      const to = Math.floor(Number(item.to));
      if (!Number.isFinite(from) || !Number.isFinite(to)) continue;
      const start = Math.max(1, Math.min(from, to));
      const end = Math.min(this._ledCount, Math.max(from, to));
      if (end < start) continue;
      wanted.push({ name: item.name == null ? "" : String(item.name), from: start, to: end });
    }
    wanted.sort((a, b) => a.from - b.from || a.to - b.to);
    const groups = [];
    let claimed = 0;
    for (const group of wanted) {
      const from = Math.max(group.from, claimed + 1);
      if (from > group.to) continue;   // wholly inside an earlier group
      groups.push({ name: group.name, from, to: group.to });
      claimed = group.to;
    }
    return groups;
  }

  // Rows of the grid, top to bottom. A row is either a group heading or a run
  // of LEDs; _ledAt and _cellOf both read this, so the hit test and the drawing
  // can never disagree. Without groups it is the plain count/columns grid.
  _layout() {
    const columns = this._columns();
    const groups = this._groupsOn ? this._configuredGroups() : [];
    const key = [this._ledCount, columns, this._serpentine(), JSON.stringify(groups)].join("|");
    if (this._layoutKey === key) return this._layoutCache;
    const rows = [];
    const cells = new Map();
    const addRun = (from, to) => {
      let index = 0;
      for (let start = from; start <= to; start += columns) {
        const leds = [];
        for (let led = start; led < start + columns && led <= to; led++) leds.push(led);
        // Serpentine counts rows within the run, so a group always starts on
        // the left whatever came before it.
        const flip = this._serpentine() && index % 2 === 1;
        for (let i = 0; i < leds.length; i++) {
          cells.set(leds[i], { row: rows.length, col: flip ? columns - 1 - i : i });
        }
        rows.push({ type: "leds", leds, flip, columns });
        index++;
      }
    };
    if (groups.length) {
      let next = 1;
      for (const group of groups) {
        if (group.from > next) addRun(next, group.from - 1);   // LEDs before this group
        rows.push({ type: "heading", text: group.name, from: group.from, to: group.to });
        addRun(group.from, group.to);
        next = group.to + 1;
      }
      if (next <= this._ledCount) addRun(next, this._ledCount);
    } else {
      addRun(1, this._ledCount);
    }
    this._layoutKey = key;
    this._layoutCache = { rows, cells, columns };
    return this._layoutCache;
  }

  // Row tops and heights for a cell size, in CSS pixels.
  _rowGeometry(cell) {
    const { rows } = this._layout();
    const headingHeight = Math.max(16, Math.round(cell * 0.6));
    const tops = [];
    let y = 0;
    for (const row of rows) {
      tops.push(y);
      y += row.type === "heading" ? headingHeight : cell;
    }
    return { tops, headingHeight, height: y };
  }

  _onPointerDown(event) {
    if (this._locked || !this._ledCount || !this._supported) return;
    const led = this._ledAt(event);
    if (led === null) return;
    event.preventDefault();
    if (this._tool === "picker") {
      const colour = this._colourOf(led);
      if (colour) this._setBrush(colour);
      this._setTool("brush");
      return;
    }
    let erase = this._tool === "eraser" || event.button === 2;
    if (!erase && sameColour(this._colourOf(led), this._brush)) erase = true;
    this._drag = { erase, led, x: event.clientX, y: event.clientY, painted: new Set([led]) };
    try {
      this._canvas.setPointerCapture(event.pointerId);
    } catch (err) {
      // Not an active pointer (synthetic event): painting works without capture.
    }
    this._set(led, erase ? null : [...this._brush]);
  }

  _onPointerMove(event) {
    if (this._locked || !this._drag) return;
    // Fill the gap a fast drag leaves between two events.
    const { x, y } = this._drag;
    const cell = this._canvas.getBoundingClientRect().width / this._columns();
    const steps = Math.max(1, Math.ceil(Math.hypot(event.clientX - x, event.clientY - y) / (cell / 3)));
    for (let i = 1; i <= steps; i++) {
      const point = { clientX: x + ((event.clientX - x) * i) / steps, clientY: y + ((event.clientY - y) * i) / steps };
      const led = this._ledAt(point);
      if (led !== null && led !== this._drag.led) {
        this._drag.led = led;
        this._drag.painted.add(led);
        this._set(led, this._drag.erase ? null : [...this._brush]);
      }
    }
    this._drag.x = event.clientX;
    this._drag.y = event.clientY;
  }

  _onPointerUp() {
    this._drag = null;
  }

  // Touch arbitration. The canvas is pan-y, so without this every swipe over
  // the grid would scroll the page and nothing could ever be painted by drag.
  //
  // iOS decides whether a touch belongs to the page's scroller when it handles
  // the FIRST touchmove, so the card gets exactly one chance to claim it, and
  // only from a listener registered {passive: false}. A touch-action change at
  // that point would be ignored; preventDefault() is the only lever.
  _onTouchStart(event) {
    if (this._locked || !this._ledCount || !this._supported) return;
    if (event.touches.length !== 1) return;   // two fingers belong to the page
    const touch = event.touches[0];
    this._touch = { x: touch.clientX, y: touch.clientY, held: false, decided: false, claimed: false };
    this._touch.timer = setTimeout(() => {
      if (!this._touch) return;
      this._touch.held = true;
      this._showClaimed(true);                // tell them the hold took
    }, HOLD_TO_PAINT_MS);
  }

  _onTouchMove(event) {
    const touch = this._touch;
    if (!touch) return;
    if (touch.decided) {
      // Keep vetoing: one preventDefault() stops the scroller starting, but a
      // later move could still hand the gesture over.
      if (touch.claimed && event.cancelable) event.preventDefault();
      return;
    }
    const point = event.touches[0];
    if (!point) return;
    const across = Math.abs(point.clientX - touch.x);
    const down = Math.abs(point.clientY - touch.y);
    // Too small to mean anything: leave the gesture undecided rather than spend
    // the one chance to claim it on screen noise. The system's own pan has a
    // movement threshold too, so a move this size starts no scroll either.
    if (across < TOUCH_NOISE_PX && down < TOUCH_NOISE_PX && !touch.held) return;
    touch.decided = true;
    clearTimeout(touch.timer);
    // Held still, or travelling clearly sideways: the stroke is a paint.
    touch.claimed = touch.held || (across >= SIDEWAYS_PX && across >= down * SIDEWAYS_RATIO);
    if (touch.claimed) {
      if (event.cancelable) event.preventDefault();
      this._showClaimed(true);
      return;
    }
    // It is a scroll. Give the gesture back and undo what pointerdown painted.
    this._showClaimed(false);
    this._abortStroke();
  }

  _endTouch() {
    if (this._touch) clearTimeout(this._touch.timer);
    this._touch = null;
    this._showClaimed(false);
  }

  _showClaimed(on) {
    if (this._canvas) this._canvas.classList.toggle("claimed", !!on);
  }

  // The browser can begin a pointer stroke and then decide the gesture was a
  // scroll, which cancels it. Whatever that stroke queued has not gone to the
  // light yet (_set only schedules, see SEND_DELAY_MS), so drop it instead of
  // letting a swipe leave an LED behind it.
  _onPointerCancel() {
    this._abortStroke();
  }

  _abortStroke() {
    const drag = this._drag;
    this._drag = null;
    if (!drag || !drag.painted) return;
    let undone = false;
    for (const led of drag.painted) {
      if (this._pending.delete(led)) undone = true;
    }
    if (!undone) return;
    if (!this._pending.size && this._timer) {
      clearTimeout(this._timer);
      this._timer = null;
    }
    this._draw();
  }

  _setTool(tool) {
    this._tool = tool;
    for (const button of this._root.querySelectorAll("[data-tool]")) {
      button.classList.toggle("active", button.dataset.tool === tool);
    }
  }

  // ----- rendering -----

  _lang() {
    const lang = ((this._config && this._config.language)
      || (this._hass && ((this._hass.locale && this._hass.locale.language) || this._hass.language))
      || "en").slice(0, 2).toLowerCase();
    return STRINGS[lang] ? lang : "en";
  }

  _t(key, vars = {}) {
    const text = STRINGS[this._lang()][key] || STRINGS.en[key] || key;
    return text.replace(/\{(\w+)\}/g, (_, name) => (name in vars ? vars[name] : `{${name}}`));
  }

  _columns() {
    const configured = Number(this._config && this._config.columns);
    if (configured >= 1) return Math.floor(configured);
    // Automatic: at least 10 per row, more until the grid fits in about half
    // the screen, so the controls under it stay in view on a phone.
    const count = this._ledCount || 1;
    const width = (this._canvas && this._canvas.clientWidth) || 360;
    const maxHeight = Math.max(200, window.innerHeight * GRID_SCREEN_SHARE);
    // Group headings take a row's worth of height each and the estimate used to
    // ignore them, so a card with groups came out much taller than the share
    // above and pushed the toolbar off screen (issue #190).
    const headings = this._configuredGroups().length;
    // Heading height matches _rowGeometry, which derives it from the cell size.
    const gridHeight = (columns) => {
      const cell = width / columns;
      return Math.ceil(count / columns) * cell + headings * Math.max(16, Math.round(cell * 0.6));
    };
    let columns = MIN_AUTO_COLUMNS;
    while (columns < count && gridHeight(columns) > maxHeight) columns++;
    return columns;
  }

  _build() {
    this.shadowRoot.innerHTML = `
      <style>
        [hidden] { display: none !important; }
        ha-card { padding: 12px 16px 16px; container-type: inline-size; }
        .header { display: flex; align-items: baseline; justify-content: space-between; gap: 8px; }
        .title { display: inline-flex; align-items: center; gap: 6px; max-width: 100%; padding: 2px 0;
          font: inherit; font-size: 1.25em; text-align: left; background: none; border: none; border-radius: 4px;
          color: var(--primary-text-color); cursor: pointer; }
        .title .name { overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
          border-bottom: 1px solid transparent; transition: border-color 140ms ease; }
        .title ha-icon { --mdc-icon-size: 17px; flex: none; color: var(--secondary-text-color);
          opacity: 0.45; transition: opacity 140ms ease, color 140ms ease, transform 140ms ease; }
        .title:hover ha-icon, .title:focus-visible ha-icon { opacity: 1; color: var(--primary-color);
          transform: translate(1px, -1px); }
        .title:hover .name, .title:focus-visible .name { border-bottom-color: var(--primary-color); }
        .title:focus { outline: none; }
        .title:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 2px; }
        @media (hover: none) { .title ha-icon { opacity: 0.75; } }
        .status { font-size: 0.85em; color: var(--secondary-text-color); text-align: right; }
        .status.error { color: var(--error-color, #db4437); }
        .message { padding: 16px 0; color: var(--secondary-text-color); }
        /* Sticky so the lock stays reachable while the grid fills the screen.
           Home Assistant's own app header is position: fixed at the top of the
           viewport, so a sticky top of 0 parks the toolbar behind it and out of
           reach on a card taller than the screen (issue #190). Offset by the
           header, plus the notch inset the header itself pads for. */
        .toolbar { position: sticky; z-index: 2; display: flex; flex-wrap: wrap; gap: 6px;
          top: calc(var(--header-height, 56px) + var(--safe-area-inset-top, 0px));
          margin: 10px 0; padding: 4px 0; background: var(--ha-card-background, var(--card-background-color)); }
        .toolbar .spacer { flex: 1; }
        .lockhint { margin: -4px 0 6px; font-size: 0.8em; color: var(--secondary-text-color); }
        button { display: inline-flex; align-items: center; gap: 4px; padding: 4px 12px; font: inherit;
          border: 1px solid var(--divider-color); border-radius: 18px; cursor: pointer;
          background: var(--card-background-color); color: var(--primary-text-color); }
        button.active { background: var(--primary-color); border-color: var(--primary-color);
          color: var(--text-primary-color, #fff); }
        button ha-icon { --mdc-icon-size: 18px; }
        /* pan-y always, so a swipe down scrolls the dashboard by default and the
           card has to earn a stroke. _onTouchMove claims the gesture on the
           first move when the finger held still or is travelling sideways. */
        canvas { display: block; width: 100%; touch-action: pan-y; border-radius: 8px; background: #111; cursor: crosshair; }
        canvas.locked { cursor: default; }
        canvas.claimed { outline: 2px solid var(--primary-color); outline-offset: -2px; }
        .colour { display: grid; grid-template-columns: auto 1fr; gap: 6px 12px; align-items: center; margin-top: 12px; }
        .brush { width: 44px; height: 44px; border-radius: 50%; grid-row: span 3; border: 2px solid var(--divider-color); }
        label { display: grid; grid-template-columns: 6.5em 1fr 3.5em; align-items: center; gap: 8px; font-size: 0.9em; }
        label span:last-child { text-align: right; font-variant-numeric: tabular-nums; }
        input[type=range] { -webkit-appearance: none; appearance: none; width: 100%; height: 14px; border-radius: 7px; margin: 0; }
        input[type=range]::-webkit-slider-thumb { -webkit-appearance: none; width: 20px; height: 20px; border-radius: 50%;
          background: #fff; border: 2px solid #555; }
        input[type=range]::-moz-range-thumb { width: 16px; height: 16px; border-radius: 50%; background: #fff; border: 2px solid #555; }
        .swatches { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; margin-top: 10px; font-size: 0.85em;
          color: var(--secondary-text-color); }
        .swatches .name { min-width: 6.5em; }
        .swatch { width: 26px; height: 26px; padding: 0; border-radius: 50%; border: 2px solid var(--divider-color); }
        .swatch.current { border-color: var(--primary-color); box-shadow: 0 0 0 2px var(--primary-color); }
        .tabs { display: flex; gap: 6px; margin-top: 10px; }
        .tabs button { flex: 1; justify-content: center; }
        .tabs .moving { color: var(--primary-color); font-size: 0.8em; }
        .tabs button.active .moving { color: inherit; }
        .motion { display: grid; gap: 6px; margin-top: 12px; }
        .effectbar { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin-top: 10px; }
        .effectbar .note { flex: 1; min-width: 12em; font-size: 0.85em; color: var(--secondary-text-color); }
        .motion label.choice { grid-template-columns: 6.5em 1fr auto; }
        .motion select { width: 100%; min-width: 0; font: inherit; padding: 4px 6px; border-radius: 6px; border: 1px solid var(--divider-color);
          background: var(--card-background-color); color: var(--primary-text-color); }
        .motion input[type=range] { background: var(--divider-color); }
        .motion .dir { min-width: 3em; justify-content: center; font-size: 1.1em; }
        .shift { display: flex; align-items: center; gap: 6px; font-size: 0.9em; }
        .shift span { min-width: 6.5em; }
        .pattern { display: grid; gap: 6px; margin-top: 12px; }
        .pattern .note, .pattern .field > span { font-size: 0.85em; color: var(--secondary-text-color); }
        .pattern .field { display: grid; gap: 4px; }
        .pattern textarea { width: 100%; box-sizing: border-box; font: 0.85em monospace; padding: 4px 6px; resize: vertical;
          border-radius: 6px; border: 1px solid var(--divider-color); background: var(--card-background-color);
          color: var(--primary-text-color); }
        .pattern .row { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
        .pattern .copied { font-size: 0.85em; color: var(--secondary-text-color); }
        .help { margin-top: 10px; font-size: 0.8em; color: var(--secondary-text-color); }
        .help .hint { display: block; margin-top: 2px; }
        @container (max-width: 480px) {
          ha-card { padding: 10px 10px 12px; }
          .toolbar button { padding: 6px 10px; }
          .toolbar button span { display: none; }
          .tabs button { padding: 4px 6px; }
          .motion label.choice { grid-template-columns: 1fr auto; }
          .motion label.choice > span:first-child { display: none; }
          label { grid-template-columns: 5.5em 1fr 3em; }
          .swatches .name { min-width: 100%; }
        }
      </style>
      <ha-card>
        <div class="header">
          <button class="title" type="button"><span class="name"></span><ha-icon icon="mdi:open-in-new"></ha-icon></button>
          <span class="status"></span>
        </div>
        <div class="message" hidden></div>
        <div class="body">
          <div class="toolbar">
            <button data-tool="brush"><ha-icon icon="mdi:brush"></ha-icon><span data-text="brush"></span></button>
            <button data-tool="eraser"><ha-icon icon="mdi:eraser"></ha-icon><span data-text="eraser"></span></button>
            <button data-tool="picker"><ha-icon icon="mdi:eyedropper"></ha-icon><span data-text="picker"></span></button>
            <span class="spacer"></span>
            <button data-action="fill"><ha-icon icon="mdi:format-color-fill"></ha-icon><span data-text="fill"></span></button>
            <button data-action="clear"><ha-icon icon="mdi:delete-outline"></ha-icon><span data-text="clear"></span></button>
            <button data-action="send"><ha-icon icon="mdi:send"></ha-icon><span data-text="send_all"></span></button>
            <button data-action="groups" hidden><ha-icon icon="mdi:format-list-group"></ha-icon><span data-text="groups"></span></button>
            <button data-action="lock"><ha-icon icon="mdi:lock-open-variant-outline"></ha-icon><span data-text="lock"></span></button>
          </div>
          <div class="lockhint" hidden></div>
          <canvas></canvas>
          <div class="effectbar" hidden>
            <span class="note" data-text="effects_help"></span>
            <button class="picture"><ha-icon icon="mdi:draw"></ha-icon><span data-text="show_picture"></span></button>
          </div>
          <div class="tabs">
            <button data-tab="colour"><ha-icon icon="mdi:palette"></ha-icon><span data-text="colour"></span></button>
            <button data-tab="motion"><ha-icon icon="mdi:motion-play-outline"></ha-icon><span data-text="motion"></span>
              <span class="moving" hidden>●</span></button>
            <button data-tab="pattern" hidden><ha-icon icon="mdi:clipboard-text-outline"></ha-icon><span data-text="pattern"></span></button>
          </div>
          <div class="panel" data-panel="colour">
          <div class="colour">
            <div class="brush"></div>
            <label><span data-text="hue"></span><input type="range" data-part="0" min="0" max="359"><span></span></label>
            <label><span data-text="saturation"></span><input type="range" data-part="1" min="0" max="100"><span></span></label>
            <label><span data-text="brightness"></span><input type="range" data-part="2" min="1" max="100"><span></span></label>
          </div>
          <div class="swatches presets"><span class="name" data-text="presets"></span></div>
          <div class="swatches used"><span class="name" data-text="used"></span></div>
          </div>
          <div class="panel motion" data-panel="motion">
            <label class="choice"><span data-text="motion"></span><select></select>
              <button class="dir" title=""></button></label>
            <label data-show="density"><span data-text="density"></span>
              <input type="range" data-motion="density" min="1" max="100"><span></span></label>
            <label data-show="speed"><span data-text="speed"></span>
              <input type="range" data-motion="speed" min="1" max="100"><span></span></label>
            <div class="shift"><span data-text="shift"></span>
              <button data-shift="-1"><ha-icon icon="mdi:chevron-left"></ha-icon></button>
              <button data-shift="1"><ha-icon icon="mdi:chevron-right"></ha-icon></button></div>
          </div>
          <div class="panel pattern" data-panel="pattern">
            <div class="note" data-text="pattern_help"></div>
            <div class="field"><span data-text="pattern_current"></span><textarea class="current" rows="2" readonly></textarea></div>
            <div class="row"><button data-pattern="copy"><ha-icon icon="mdi:content-copy"></ha-icon><span data-text="copy_pattern"></span></button>
              <span class="copied" data-note="copy"></span></div>
            <div class="field"><span data-text="pattern_paste"></span>
              <textarea class="paste" rows="2" placeholder="#FF0000*15, #0000FF*45" spellcheck="false"></textarea></div>
            <div class="row"><button data-pattern="apply"><ha-icon icon="mdi:check"></ha-icon><span data-text="apply_pattern"></span></button></div>
            <div class="field"><span data-text="automation"></span><textarea class="yaml" rows="6" readonly></textarea></div>
            <div class="row"><button data-pattern="copy_yaml"><ha-icon icon="mdi:content-copy"></ha-icon><span data-text="copy_automation"></span></button>
              <span class="copied" data-note="copy_yaml"></span></div>
          </div>
          <div class="help"><span data-text="help"></span>
            <span class="hint" data-text="open_help"></span></div>
        </div>
      </ha-card>`;
    this._root = this.shadowRoot;
    this._canvas = this._root.querySelector("canvas");
    this._canvas.addEventListener("pointerdown", (e) => this._onPointerDown(e));
    this._canvas.addEventListener("pointermove", (e) => this._onPointerMove(e));
    this._canvas.addEventListener("pointerup", () => this._onPointerUp());
    this._canvas.addEventListener("pointercancel", () => this._onPointerCancel());
    // {passive: false} is what makes the veto possible at all: with a passive
    // listener the scroll has already started by the time the card is told.
    this._canvas.addEventListener("touchstart", (e) => this._onTouchStart(e), { passive: false });
    this._canvas.addEventListener("touchmove", (e) => this._onTouchMove(e), { passive: false });
    this._canvas.addEventListener("touchend", () => this._endTouch());
    this._canvas.addEventListener("touchcancel", () => this._endTouch());
    this._canvas.addEventListener("contextmenu", (e) => e.preventDefault());
    for (const button of this._root.querySelectorAll("[data-tool]")) {
      button.addEventListener("click", () => this._setTool(button.dataset.tool));
    }
    const actions = {
      fill: () => this._fill(), clear: () => this._clear(), send: () => this._sendAll(),
      lock: () => this._setLocked(!this._locked),
      groups: () => { this._groupsOn = !this._groupsOn; this._layoutKey = null; this._updateModes(); this._draw(); },
    };
    for (const button of this._root.querySelectorAll("[data-action]")) {
      button.addEventListener("click", () => actions[button.dataset.action]());
    }
    for (const input of this._root.querySelectorAll(".colour input[type=range]")) {
      input.addEventListener("input", () => {
        this._brush[Number(input.dataset.part)] = Number(input.value);
        this._updateColour();
      });
    }
    for (const button of this._root.querySelectorAll("[data-tab]")) {
      button.addEventListener("click", () => { this._tab = button.dataset.tab; this._renderTabs(); });
    }
    const motionSelect = this._root.querySelector(".motion select");
    motionSelect.addEventListener("change", () => this._setMotion({ name: motionSelect.value }));
    this._root.querySelector(".motion .dir").addEventListener(
      "click", () => this._setMotion({ reverse: !this._motion.reverse }),
    );
    for (const input of this._root.querySelectorAll(".motion input[type=range]")) {
      const key = input.dataset.motion;
      input.addEventListener("input", () => { input.nextElementSibling.textContent = `${input.value}%`; });
      input.addEventListener("change", () => this._setMotion({ [key]: Number(input.value) }));
    }
    this._root.querySelector(".effectbar .picture").addEventListener("click", () => this._sendAll());
    this._root.querySelector(".title").addEventListener("click", () => this._moreInfo());
    const patternPanel = this._root.querySelector(".pattern");
    patternPanel.querySelector('[data-pattern="copy"]').addEventListener("click", () => this._copy(
      patternPanel.querySelector(".current"), patternPanel.querySelector('[data-note="copy"]')));
    patternPanel.querySelector('[data-pattern="copy_yaml"]').addEventListener("click", () => this._copy(
      patternPanel.querySelector(".yaml"), patternPanel.querySelector('[data-note="copy_yaml"]')));
    patternPanel.querySelector('[data-pattern="apply"]').addEventListener("click", () => this._applyPattern());
    for (const button of this._root.querySelectorAll(".shift button")) {
      button.addEventListener("click", () => this._shift(Number(button.dataset.shift)));
    }
    const presets = this._root.querySelector(".presets");
    for (const colour of PRESETS) presets.appendChild(this._swatch(colour));
    this._setTool(this._tool);
    if (this.isConnected) this.connectedCallback();
  }

  _swatch(colour) {
    const button = document.createElement("button");
    button.className = "swatch";
    button.style.background = css(colour);
    button.title = `${colour[0]}° · ${colour[1]}% · ${colour[2]}%`;
    button.dataset.colour = colour.join(",");
    button.addEventListener("click", () => this._setBrush(colour));
    return button;
  }

  _render() {
    if (!this._root || !this._hass) return;
    for (const el of this._root.querySelectorAll("[data-text]")) el.textContent = this._t(el.dataset.text);
    // Icon-only toolbar on narrow cards: keep the name as a tooltip
    for (const el of this._root.querySelectorAll(".toolbar button [data-text]")) {
      el.parentElement.title = el.textContent;
      el.parentElement.setAttribute("aria-label", el.textContent);
    }
    this._renderTabs();
    this._updateModes();
    const entity = this._config && this._config.entity;
    const state = entity && this._hass.states[entity];
    if (!this._ledCount && state && state.attributes.led_count) {
      this._ledCount = state.attributes.led_count;
      this._layoutKey = null;
    }
    let message = "";
    if (!entity) message = this._t("no_entity");
    else if (this._loadError) message = this._loadError;
    else if (!this._supported) message = this._t("not_supported");
    else if (!this._ledCount) message = this._t("waiting");
    const box = this._root.querySelector(".message");
    box.hidden = !message;
    box.textContent = message;
    this._root.querySelector(".body").hidden = !!message;
    this._updateHeader();
    this._updateColour();
    this._renderMotion();
    this._renderEffects();
    this._renderPattern();
    this._draw();
  }

  _renderPattern() {
    if (!this._root) return;
    // An integration without pattern support sends no pattern: no tab.
    const available = this._pattern !== null;
    this._root.querySelector('[data-tab="pattern"]').hidden = !available;
    if (!available && this._tab === "pattern") { this._tab = "colour"; this._renderTabs(); }
    const panel = this._root.querySelector(".pattern");
    const pattern = this._pattern || "";
    panel.querySelector(".current").value = pattern;
    // A YAML double-quoted string: a JSON string is one, and # needs quoting.
    const entity = (this._config && this._config.entity) || "light.my_lamp";
    panel.querySelector(".yaml").value = [
      "action: lednetwf_ble.set_paint_pattern",
      "target:",
      `  entity_id: ${entity}`,
      "data:",
      `  pattern: ${JSON.stringify(pattern)}`,
    ].join("\n");
  }

  _renderTabs() {
    if (!this._root) return;
    for (const button of this._root.querySelectorAll("[data-tab]")) {
      button.classList.toggle("active", button.dataset.tab === this._tab);
    }
    for (const panel of this._root.querySelectorAll("[data-panel]")) {
      panel.hidden = panel.dataset.panel !== this._tab;
    }
  }

  _renderMotion() {
    if (!this._root) return;
    this._root.querySelector('[data-tab="motion"] .moving').hidden = this._motion.name === "still";
    const select = this._root.querySelector(".motion select");
    const names = STRINGS[this._lang()] ? STRINGS[this._lang()].motions : STRINGS.en.motions;
    const key = this._motions.join(",") + this._lang();
    if (select.dataset.key !== key) {
      select.dataset.key = key;
      select.replaceChildren(...this._motions.map((name) => {
        const option = document.createElement("option");
        option.value = name;
        // A motion the card has no name for (another light type): tidy the key.
        option.textContent = names[name] || STRINGS.en.motions[name]
          || name.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());
        return option;
      }));
    }
    const motion = this._motion;
    select.value = motion.name;
    const dir = this._root.querySelector(".motion .dir");
    dir.hidden = !this._directional.includes(motion.name);
    dir.textContent = motion.reverse ? "←" : "→";
    dir.title = this._t("direction");
    for (const input of this._root.querySelectorAll(".motion input[type=range]")) {
      const value = motion[input.dataset.motion];
      input.value = value;
      input.nextElementSibling.textContent = `${value}%`;
    }
    // Density is for the star motions. A light with its own motion list
    // (none of the star names) shows it for every motion but still, unless
    // the integration says the light has no density setting.
    const starList = this._motions.some((name) => STAR_MOTIONS.includes(name));
    const densityMotion = starList ? STAR_MOTIONS.includes(motion.name) : motion.name !== "still";
    this._root.querySelector('[data-show="density"]').hidden = !this._usesDensity || !densityMotion;
    this._root.querySelector('[data-show="speed"]').hidden = motion.name === "still";
  }

  // Effects are a whole-light mode and belong to Home Assistant's own UI. The
  // card only reports when an effect is running, because the lamp cannot
  // report its picture and the grid would otherwise show something the lamp
  // is not showing.
  _renderEffects() {
    if (!this._root || !this._hass) return;
    const state = this._config && this._hass.states[this._config.entity];
    const attrs = (state && state.attributes) || {};
    const current = state && state.state === "on" && attrs.effect ? attrs.effect : "";
    this._root.querySelector(".effectbar").hidden = !current;
    this._updateStatus();
  }

  _updateHeader() {
    if (!this._root || !this._hass) return;
    const entity = this._config && this._config.entity;
    const state = entity && this._hass.states[entity];
    const title = this._root.querySelector(".title");
    title.querySelector(".name").textContent =
      (this._config && this._config.title) || (state && state.attributes.friendly_name) || entity || "LEDnetWF";
    title.title = this._t("open_settings");
    title.setAttribute("aria-label", this._t("open_settings"));
    this._updateStatus();
  }

  _updateStatus() {
    if (!this._root) return;
    const status = this._root.querySelector(".status");
    const state = this._config && this._hass && this._hass.states[this._config.entity];
    let text;
    if (this._error) text = this._t("send_failed", { error: this._error });
    else if (state && state.state === "unavailable") text = this._t("unavailable");
    else if (this._sending) text = this._t("sending");
    else if (state && state.state === "on" && state.attributes.effect) {
      text = this._t("effect_on", { effect: state.attributes.effect });
    } else if (this._ledCount) {
      let lit = 0;
      for (let led = 1; led <= this._ledCount; led++) if (this._colourOf(led)) lit++;
      text = this._t("lit", { lit, count: this._ledCount });
    } else text = "";
    status.textContent = text;
    status.classList.toggle("error", !!this._error);
  }

  _updateColour() {
    if (!this._root) return;
    const [h, s, v] = this._brush;
    this._root.querySelector(".brush").style.background = css(this._brush);
    const inputs = this._root.querySelectorAll(".colour input[type=range]");
    const units = ["°", "%", "%"];
    inputs.forEach((input, i) => {
      input.value = this._brush[i];
      input.nextElementSibling.textContent = `${this._brush[i]}${units[i]}`;
    });
    const hues = [0, 60, 120, 180, 240, 300, 360].map((x) => css([x, s, v])).join(", ");
    inputs[0].style.background = `linear-gradient(to right, ${hues})`;
    inputs[1].style.background = `linear-gradient(to right, ${css([h, 0, v])}, ${css([h, 100, v])})`;
    inputs[2].style.background = `linear-gradient(to right, ${css([h, s, 1])}, ${css([h, s, 100])})`;
    for (const swatch of this._root.querySelectorAll(".swatch")) {
      swatch.classList.toggle("current", swatch.dataset.colour === this._brush.join(","));
    }
  }

  _draw() {
    if (this._frame) return;
    this._frame = requestAnimationFrame(() => {
      this._frame = null;
      this._drawNow();
    });
  }

  _drawNow() {
    const canvas = this._canvas;
    if (!canvas || !this._ledCount) return;
    const columns = this._columns();
    const width = canvas.clientWidth;
    if (!width) return;
    const cell = width / columns;
    const { rows } = this._layout();
    const { tops, headingHeight, height } = this._rowGeometry(cell);
    const ratio = window.devicePixelRatio || 1;
    canvas.style.height = `${height}px`;
    canvas.width = Math.round(width * ratio);
    canvas.height = Math.round(height * ratio);
    const ctx = canvas.getContext("2d");
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    ctx.clearRect(0, 0, width, height);
    const radius = cell * 0.38;
    const numbers = this._config.show_numbers && cell >= 22;
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    // Group names, centred over the rows of LEDs they belong to.
    ctx.font = `${Math.max(10, Math.floor(headingHeight * 0.62))}px sans-serif`;
    ctx.fillStyle = "#9b9b9b";
    for (let index = 0; index < rows.length; index++) {
      if (rows[index].type !== "heading") continue;
      const text = rows[index].text;
      if (text) ctx.fillText(text, width / 2, tops[index] + headingHeight / 2);
    }
    ctx.font = `${Math.max(8, Math.floor(cell * 0.3))}px sans-serif`;
    for (let led = 1; led <= this._ledCount; led++) {
      const cellAt = this._cellOf(led);
      if (!cellAt) continue;
      const [row, col] = cellAt;
      const x = col * cell + cell / 2;
      const y = tops[row] + cell / 2;
      const colour = this._colourOf(led);
      ctx.beginPath();
      ctx.arc(x, y, radius, 0, Math.PI * 2);
      ctx.fillStyle = colour ? css(colour) : "#2b2b2b";
      ctx.fill();
      ctx.lineWidth = 1;
      ctx.strokeStyle = colour ? "rgba(255,255,255,0.35)" : "#444";
      ctx.stroke();
      if (numbers) {
        const light = colour && colour[2] > 60 && (colour[1] < 50 || (colour[0] > 40 && colour[0] < 200));
        ctx.fillStyle = light ? "#000" : "#bbb";
        ctx.fillText(String(led), x, y);
      }
    }
    this._updateStatus();
    this._updateUsed();
  }

  _updateUsed() {
    const box = this._root.querySelector(".used");
    const colours = this._usedColours();
    const key = colours.map((c) => c.join(",")).join(";");
    if (key === this._usedKey) return;
    this._usedKey = key;
    for (const swatch of [...box.querySelectorAll(".swatch")]) swatch.remove();
    for (const colour of colours) box.appendChild(this._swatch(colour));
    box.hidden = !colours.length;
    this._updateColour();
  }
}

if (!customElements.get(CARD_TYPE)) {
  customElements.define(CARD_TYPE, LednetwfPaintCard);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: CARD_TYPE,
    name: "LEDnetWF paint",
    description: "Paint the LEDs of a light one by one.",
  });
}
