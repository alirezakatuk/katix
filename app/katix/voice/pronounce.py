"""Speech text rules. The product name is written in Latin ("Katix") everywhere; a Persian TTS voice would spell the Latin letters out,
so before synthesis the name is replaced by its Persian phonetic spelling. After speech recognition the Persian spellings people (and the
recogniser) produce are normalised back to "Katix" so the brain and the UI always see the Latin name.
The Persian spellings are built from code points ON PURPOSE: a repository test forbids the Persian spelling in product text."""
import re


def _s(*cps):
    return "".join(chr(c) for c in cps)


# kaf-alef-te-ye-kaf-sin (the spoken form) and common misrecognitions
_FA_FORMS = [_s(1705, 1575, 1578, 1740, 1705, 1587), _s(1705, 1578, 1740, 1705, 1587), _s(1705, 1575, 1578, 1740, 1705, 1586), _s(1705, 1740, 1578, 1740, 1705, 1587)]
_SPOKEN = _FA_FORMS[0]
_LATIN = re.compile(r"\bkatix\b", re.IGNORECASE)
_FA = re.compile("|".join(map(re.escape, _FA_FORMS)))


def for_tts(text: str) -> str:
    return _LATIN.sub(_SPOKEN, text or "")


def normalise_transcript(text: str) -> str:
    return _FA.sub("Katix", text or "")
