"""The words that stand for a yes, a no and "show me", wherever somebody writes them. The page has the same ones in page/reply.js."""

import re
import unicodedata

YES = re.compile(r"(?:(?:yes|yeah|yep|sure|ok|okay|please|go ahead|do it|do that|go on)(?: |$))+$")
NO = re.compile(r"(?:no|nope|no thanks|no thank you|not now|never ?mind|leave it)$")
SHOW = re.compile(r"(?:(?:please )?show (?:me|it|more|all)(?: (?:it|that|more|all|everything|the (?:list|table|rows|records|numbers|details|working)))?|details|more|how (?:do you know|did you (?:get|work out|find)) (?:that|this|it)(?: out)?|how do you know"
                  r"|how did you work (?:it|that) out|why did you (?:say|suggest|think|tell me|do) (?:that|this|it|so))$")


def plainly(text):
    return " ".join("".join(c if c == " " or unicodedata.category(c)[0] in "LN" else " " for c in re.sub(r"[’']", "", str(text).lower())).split())
