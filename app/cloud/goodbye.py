"""When a call is over. You say it in a hundred ways ("okay that's it, cut the call", "hung up", "phone rakh do"), speech recognition writes some of them
wrong, and one fixed sentence never holds them all: on 2026-12-24 XENIO said a kind word to "you can hung up" and went on listening. So this looks for what is
meant: is there a goodbye in it, is it not turned round ("don't hang up"), and is there anything else in it that still has to be done first?"""

from __future__ import annotations

import re

# plainly about ending this call, wherever it stands in the sentence
_PLAIN = re.compile(
    r"\b(?:(?:hang|hung|hanging|hand) ?(?:it |this |the (?:call|phone) )?up(?: (?:the|this|my) (?:call|phone))?"
    r"|(?:cut|end|drop|close|finish|stop|disconnect|kill|leave|quit)(?:ting|ing|ping)? (?:off )?(?:the |this |my |our )?(?:phone ?)?(?:call|phone|line)(?: off)?"
    r"|(?:cut|put|switch|turn) (?:the |this )?(?:call|phone) (?:off|down)|disconnect(?: (?:it|now|me))?"
    r"|(?:call|phone)(?: ko)? (?:kaa?t|cut|khatam|band|bandh|rakh|disconnect)(?: ?(?:do|de|dena|dijiye|kar(?:o|do| do| de| dena)?|sakte ho|deta hoon|deti hoon|raha hoon|rahi hoon))*"
    r"|(?:kaa?t|rakh) (?:do|dena|dijiye|de)|rakht[ai] h(?:oo|u)n?)\b"
    r"|(?:कॉल|फ़ोन|फोन)(?: को)? ?(?:काट|कट|रख|बंद|खत्म|ख़त्म)(?: ?(?:दो|दे|देना|कर|करो|दीजिए|देता हूं|देती हूं|रहा हूं|रही हूं))*|काट (?:दो|दीजिए)|रख(?:ता|ती) (?:हूं|हूँ)", re.IGNORECASE)
# a goodbye only when nothing else is said: "I have to go" is one, "I have to go to Delhi" is not
_SOFT = re.compile(
    r"\b(?:(?:good ?)?bye(?: ?bye)?|tata|alvida|good ?night|shubh ratri|(?:talk|speak)(?: to you| with you)? (?:later|soon|tomorrow)|(?:catch|see|call) you(?: (?:later|soon|tomorrow|around))?|take care"
    r"|that(?:['’]?s| is| was| will be| would be)(?: (?:all|it|enough|everything))+|thats (?:all|it|enough)|nothing(?: (?:else|more))?|no(?:thing)? more|bas(?: itna hi| ho gaya)?|enough"
    r"|i(?:['’]?ve| have)? ?(?:got to|gotta|have to|need to|must|should|want to) (?:go|leave|run|sleep|hang)(?: to (?:bed|sleep))?|gotta go"
    r"|i(?:['’]?m| am|['’]?ll| will)? ?(?:going|go|leaving|off|sleeping|sleep)(?: to (?:bed|sleep))?"
    r"|(?:i(?:['’]?m| am)|we(?:['’]?re| are)|all) (?:done|finished|good|set)|(?:okay|ok) (?:done|finished)|done for (?:now|today|tonight)|(?:stop|quit) (?:listening|talking)|you (?:can|may|could) (?:go|leave|rest|sleep|cut|stop)(?: it)?|cut it(?: off)?|leave it"
    r"|chalo|chalta h(?:oo|u)n?|chalti h(?:oo|u)n?|jaa? raha h(?:oo|u)n?|jaa? rahi h(?:oo|u)n?|phir milte hain?|baad m(?:e|ei)n baat karte hain?)\b|अलविदा|बाय|बस|शुभ रात्रि|फिर मिलते हैं|चलता हूं|चलती हूं", re.IGNORECASE)
_NOT = re.compile(r"\b(?:do not|don['’]?t|dont|never|not yet|wait|hold on|before (?:you|we|i)|without|why|did|who|when|if|unless|until|mat|nahi+n?|abhi nahi+n?)\b|मत|नहीं|रुको|\?\s*$", re.IGNORECASE)
_SMALL = re.compile(
    r"\b(?:ok(?:ay)?|yes|yeah|yep|sure|please|no|nope|nah|great|alright|all right|perfect|thanks?|thank you|thankyou|a lot|so much|very much|xenio|bro|bhai|sir|man|yaar|dude|now|then|for (?:now|today|tonight|this)|today|tonight|just"
    r"|so|and|well|actually|hey|anyway|fine|cool|good|nice|got it|you|can|may|could|should|it|the|a|call|phone|we|i|i['’]?(?:m|ll|ve)|am|will|have|is|are|that|this|to|haan?|ji|theek hai|thik hai|accha|achha|chalo|toh|ab|or|also|sab|all|done|everything"
    r"|right|really|said|told|nothing|else|more|here|from my side|from me|up|off|do|let['’]?s|let us|let me|go ahead|as well|too|sorry|my|friend|dear|love you|time|its|it['’]?s)\b|[^\w\s]|धन्यवाद|ठीक है|अच्छा|हां|हाँ|जी|नहीं", re.IGNORECASE)
_JOINS = re.compile(r"^(?:\W|\b(?:and|then|so|ok(?:ay)?|please|now|after that|you can|you may|can you|also)\b)+|(?:\W|\b(?:and|then|so|after that|please|you can|you may|can you|also|just)\b)+$", re.IGNORECASE)

# XENIO's own last words are a goodbye: then it goes, too
_SAID_BYE = re.compile(r"(?:\b(?:good ?bye|bye(?: bye)?|good ?night|talk to you (?:soon|later|tomorrow)|speak (?:soon|later)|see you(?: soon| later| tomorrow)?|sleep well|take care|hanging up(?: now)?|i(?:['’]?ll| will) (?:hang up|let you go)(?: now)?|ending the call(?: now)?)\b|अलविदा|शुभ रात्रि)"
                       r"[^.!?]{0,24}[.! ]*$", re.IGNORECASE)
_YES = re.compile(r"\W*(?:yes|yeah|yep|yup|ya|yah|sure|ok(?:ay)?|please|of course|fine|alright|you can|you may|go ahead|do it|haan?|ji|theek hai|thik hai|thanks?|thank you|that['’]?s fine|no problem|हां|हाँ|जी|ठीक है)\b", re.IGNORECASE)
_BUT = re.compile(r"\b(?:but|wait|no|not|don['’]?t|first|before|one more|also|and|what|how|when|who|add|send|tell|remind|lekin|ruko|nahi+n?)\b", re.IGNORECASE)


def _left(text: str) -> str:
    return " ".join(_SMALL.sub(" ", text).split())


def over(text: str, practising: bool = False) -> str | None:
    """None: you go on talking. "": you want to end the call. Anything else: what is still to be done first ("remind me at 8 and hang up").
    ``practising``: in a practice interview "I'm done" ends your answer, not the call."""
    text = " ".join((text or "").split())
    if not text or _NOT.search(text):
        return None
    if m := _PLAIN.search(text):
        rest = _PLAIN.sub(" ", text)
        if not _left(_SOFT.sub(" ", rest)):
            return ""
        first = _JOINS.sub("", " ".join(rest.split()))
        # "cut the call with Priya at five" is about another call; "send it and cut the call" is a wish, then a goodbye
        return None if re.match(r"\s*(?:with|to|from|at|on|for|between)\b(?! (?:now|today|tonight)\b)", text[m.end():], re.IGNORECASE) else first
    if practising or not _SOFT.search(text):
        return None
    return "" if not _left(_SOFT.sub(" ", text)) else None


def leaves(text: str) -> bool:
    """A goodbye by its own word, and not only "all done" or "that's it"."""
    return bool(_PLAIN.search(text) or re.search(r"\b(?:bye|tata|alvida|good ?night|(?:talk|see|catch) (?:to )?you|gotta go)\b", text, re.IGNORECASE)) and not _NOT.search(text)


def agrees(text: str) -> bool:
    """To "shall I hang up?": any short yes, thanks, or goodbye, also one that was written down a little wrong."""
    return over(text) == "" or bool(_YES.match(text)) and len(text.split()) <= 7 and not _BUT.search(text)


def says_goodbye(said: str) -> bool:
    """XENIO's own answer ends as the end of a call does."""
    return "?" not in said[-160:] and bool(_SAID_BYE.search(said))
