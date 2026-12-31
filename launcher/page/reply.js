'use strict';
/* How Mello answers on a screen: one message, which appears as somebody would say it, one word after the other, while the light speaks. Whoever wants
   to answer says a word. Nobody has to choose a button. */
const YES = /^(?:(?:yes|yeah|yep|sure|ok|okay|please|go ahead|do it|do that|go on)(?: |$))+$/, NO = /^(?:no|nope|no thanks|no thank you|not now|never ?mind|leave it)$/, REST = /^(?:you decide|decide(?: the rest)?(?: for me)?|whatever you think|your choice)$/;
const SHOW = /^(?:(?:please )?show (?:me|it|more|all)(?: (?:it|that|more|all|everything|the (?:list|table|rows|records|numbers|details|working)))?|details|more|how (?:do you know|did you (?:get|work out|find)) (?:that|this|it)(?: out)?|how do you know|how did you work (?:it|that) out|why did you (?:say|suggest|think|tell me|do) (?:that|this|it|so))$/;
const plainly = text => text.toLowerCase().replace(/[’']/g, '').replace(/[^\p{L}\p{N} ]+/gu, ' ').replace(/\s+/g, ' ').trim();
const aloudNow = () => !!window.speechSynthesis?.speaking; let beat = 0;
function reply(at, words, moves = true) {
  if (at.dataset.words === words) return; at.dataset.words = words; clearInterval(beat); if (!words) { at.replaceChildren(); if (moves) mood('think'); return; }
  const parts = words.split(/(?<=\s)/); at.replaceChildren(...parts.map((w, i) => { const one = document.createElement('span'); one.textContent = w; one.style.setProperty('--i', Math.min(i, 70)); return one; })); at.scrollIntoView({ block: 'nearest' });
  if (!moves || aloudNow()) return; let n = Math.min(parts.length, 70) / 5; mood('speak'); beat = setInterval(() => { sight.word = 1; if (--n > 0) return; clearInterval(beat); if (sight.mood === 'speak' && !aloudNow()) mood(/\?$/.test(words.trim()) ? 'wait' : 'rest'); }, 175);
}
