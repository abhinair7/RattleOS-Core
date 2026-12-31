/* The pace of a talk. How long it waits before it answers depends on what was said, as with people: after a whole question at once, and in the middle of
   a sentence longer. Then it speaks as soon as the first sentence is there, and not when the last one is. */
const HANGS = /(?:^|[\s,])(?:and|or|but|the|an?|to|of|for|with|in|on|at|from|by|into|than|as|because|if|when|while|where|that|which|who|whose|is|are|was|were|am|my|our|your|their|his|its|this|these|some|any|every|each|about|between|until|so|then|not|um+|uh+|er+|like|please|maybe|also|number|order|invoice|machine)[,.…]*$/i;
const OPENS = /^(?:ok(?:ay)?,? |so,? |and |hey,? |mello(?:bell)?,? |please |can you |could you |would you )*(?:what|who|whom|whose|when|where|why|how|which|is|are|was|were|do|does|did|has|have|had|can|could|should|shall|will|would|show|open|find|tell|give|make|build|send|write|book|stop|start|ship|add|set|change|remind|call|read|check|compare|explain|cancel|close|play|sort|plan|order)\b/i;
const SHORT = /^(?:yes|yeah|yep|no|nope|ok(?:ay)?|sure|right|correct|go ahead|do it|stop|cancel|undo|thanks?(?: you)?|never mind)(?:,? (?:please|thanks?|do it|go ahead|that.s (?:right|fine|it)))?[.!,]*$/i;
/* Milliseconds of silence after which somebody has finished. */
function patience(text, answering) {
  const said = (text || '').trim(), words = said.split(/\s+/).filter(Boolean).length;
  if (!words) return 1300;
  if (SHORT.test(said)) return answering ? 250 : 500;
  if (/,$/.test(said) || HANGS.test(said)) return 1300;
  return words > 2 && (/[.?!]$/.test(said) || OPENS.test(said)) ? 500 : 850;
}
/* How much of a text that is still being written can be said already: up to the end of the last whole sentence. */
function sayable(text) {
  let end = 0; for (const m of text.matchAll(/[.!?]["”’)]*\s+(?=["“(]?[A-Z0-9])/g)) { const word = text.slice(0, m.index).split(/\s/).pop(); if (!/^(?:Mr|Mrs|Ms|Dr|St|No|vs|e\.g|i\.e|approx|Inc|Ltd|Co|\w)$/i.test(word) && !/^\d+$/.test(text.slice(end, m.index).trim())) end = m.index + m[0].length; }
  return end;
}
