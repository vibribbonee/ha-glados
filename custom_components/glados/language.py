"""The language she speaks, and the few sentences that can never wait for a translation.

Her lines are written in English. Which language she should speak follows from the
voice that says them: a Dutch voice reading English is no use to anyone. So unless the
setting names a language, it is the one of the home's preferred voice assistant. In
another language than English, the chat agent translates her lines (once each; they
are remembered), and the chat agent itself is told which language to speak.

Smoke, gas and water do not wait for a chat agent: those are translated here.
"""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.core import HomeAssistant

from .const import CONF_LANGUAGE

_LOGGER = logging.getLogger(__name__)

NAMES = {
    "bg": "Bulgarian", "ca": "Catalan", "cs": "Czech", "da": "Danish", "de": "German", "el": "Greek",
    "es": "Spanish", "et": "Estonian", "fi": "Finnish", "fr": "French", "he": "Hebrew", "hi": "Hindi",
    "hr": "Croatian", "hu": "Hungarian", "id": "Indonesian", "it": "Italian", "ja": "Japanese",
    "ko": "Korean", "lt": "Lithuanian", "lv": "Latvian", "nb": "Norwegian", "no": "Norwegian",
    "nl": "Dutch", "pl": "Polish", "pt": "Portuguese", "ro": "Romanian", "ru": "Russian",
    "sk": "Slovak", "sl": "Slovenian", "sr": "Serbian", "sv": "Swedish", "th": "Thai",
    "tr": "Turkish", "uk": "Ukrainian", "vi": "Vietnamese", "zh": "Chinese", "ar": "Arabic",
}
_CODES = {name.lower(): code for code, name in NAMES.items()}


def language_code(hass: HomeAssistant, options: dict[str, Any] | None) -> str:
    """Two letters: the setting (a name or a code), else her voice's language, else en."""
    chosen = str((options or {}).get(CONF_LANGUAGE) or "").strip().lower()
    if chosen:
        return _CODES.get(chosen, chosen[:2] if len(chosen) in (2, 5) else "en")
    if "assist_pipeline" not in hass.config.components:
        return "en"
    try:
        from homeassistant.components.assist_pipeline import async_get_pipeline  # noqa: PLC0415
        return str(async_get_pipeline(hass).tts_language or "en")[:2].lower()
    except Exception:  # noqa: BLE001 - no voice assistant yet
        return "en"


def spoken_language(hass: HomeAssistant, options: dict[str, Any] | None) -> str:
    """The language's English name, or '' for English (and for one nobody here knows)."""
    return NAMES.get(language_code(hass, options), "")


# kind -> word, per language; then the sentences. {number} is said digit by digit.
_KINDS = {
    "nl": {"Smoke": "Rook", "Gas": "Gas", "Carbon monoxide": "Koolmonoxide", "A water leak": "Lekkage",
           "A safety alarm": "Veiligheidsalarm"},
    "de": {"Smoke": "Rauch", "Gas": "Gas", "Carbon monoxide": "Kohlenmonoxid", "A water leak": "Wasseraustritt",
           "A safety alarm": "Sicherheitsalarm"},
    "fr": {"Smoke": "Fumée", "Gas": "Gaz", "Carbon monoxide": "Monoxyde de carbone", "A water leak": "Fuite d'eau",
           "A safety alarm": "Alarme de sécurité"},
    "es": {"Smoke": "Humo", "Gas": "Gas", "Carbon monoxide": "Monóxido de carbono", "A water leak": "Fuga de agua",
           "A safety alarm": "Alarma de seguridad"},
    "it": {"Smoke": "Fumo", "Gas": "Gas", "Carbon monoxide": "Monossido di carbonio", "A water leak": "Perdita d'acqua",
           "A safety alarm": "Allarme di sicurezza"},
    "pt": {"Smoke": "Fumo", "Gas": "Gás", "Carbon monoxide": "Monóxido de carbono", "A water leak": "Fuga de água",
           "A safety alarm": "Alarme de segurança"},
}
_FIRE = {
    "nl": "Waarschuwing. {kind} gedetecteerd. Plaats: {where}. Dit is geen test. Verlaat nu het gebouw. Bel daarna {number}. Van buiten.",
    "de": "Warnung. {kind} erkannt. Ort: {where}. Dies ist keine Übung. Verlassen Sie sofort das Gebäude. Rufen Sie dann {number} an. Von draußen.",
    "fr": "Attention. {kind} : détection. Lieu : {where}. Ceci n'est pas un exercice. Quittez le bâtiment maintenant. Appelez ensuite {number}. De l'extérieur.",
    "es": "Atención. {kind}: detectado. Lugar: {where}. Esto no es un simulacro. Salgan del edificio ahora. Después llamen a {number}. Desde fuera.",
    "it": "Attenzione. {kind}: rilevamento. Luogo: {where}. Questa non è una prova. Uscite subito dall'edificio. Poi chiamate {number}. Da fuori.",
    "pt": "Atenção. {kind}: detetado. Local: {where}. Isto não é um teste. Saiam do edifício agora. Depois liguem para {number}. Do lado de fora.",
}
_LEAK = {
    "nl": "Waarschuwing. {kind} gedetecteerd. Plaats: {where}. Draai het water dicht. Ga dan kijken. Nu.",
    "de": "Warnung. {kind} erkannt. Ort: {where}. Drehen Sie das Wasser ab. Sehen Sie dann nach. Jetzt.",
    "fr": "Attention. {kind} : détection. Lieu : {where}. Coupez l'eau. Puis vérifiez. Maintenant.",
    "es": "Atención. {kind}: detectada. Lugar: {where}. Cierren el agua. Después, compruébenlo. Ahora.",
    "it": "Attenzione. {kind}: rilevamento. Luogo: {where}. Chiudete l'acqua. Poi controllate. Subito.",
    "pt": "Atenção. {kind}: detetada. Local: {where}. Fechem a água. Depois verifiquem. Agora.",
}
_CHECK = {
    "nl": "Waarschuwing. {kind}. Plaats: {where}. Ga nu kijken.",
    "de": "Warnung. {kind}. Ort: {where}. Bitte sehen Sie sofort nach.",
    "fr": "Attention. {kind}. Lieu : {where}. Allez vérifier maintenant.",
    "es": "Atención. {kind}. Lugar: {where}. Compruébenlo ahora.",
    "it": "Attenzione. {kind}. Luogo: {where}. Controllate subito.",
    "pt": "Atenção. {kind}. Local: {where}. Verifiquem agora.",
}
_SERVICES = {
    "nl": "de hulpdiensten", "de": "den Notruf", "fr": "les secours", "es": "los servicios de emergencia",
    "it": "i soccorsi", "pt": "os serviços de emergência"}


def safety_words(code: str, kind: str, where: str, fire: bool, number: str) -> str:
    """The safety warning in this language, or '' when it has none (English is said).

    number: digits such as "112", or '' when the country's is unknown."""
    if code not in _FIRE:
        return ""
    said = " ".join(number) if number else _SERVICES[code]
    pool = _FIRE if fire else _LEAK if "leak" in kind.lower() else _CHECK
    return pool[code].format(
        kind=_KINDS[code].get(kind, kind), where=where, number=said)
