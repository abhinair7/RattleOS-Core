'use strict';
/* It sees a page in two ways only: what somebody selects and sends to it with the menu, and what they type on a site that they allowed for that. */
importScripts('talk.js');
chrome.runtime.onInstalled.addListener(() => {
  chrome.contextMenus.create({ id: 'look', title: 'What do we know about “%s”?', contexts: ['selection'] });
  chrome.contextMenus.create({ id: 'beside', title: 'Help me while I write here', contexts: ['editable'], documentUrlPatterns: ['https://*/*', 'http://*/*'] });
  settle();
});
chrome.sidePanel.setPanelBehavior({ openPanelOnActionClick: true });
chrome.contextMenus.onClicked.addListener((info, tab) => {
  chrome.sidePanel.open({ tabId: tab.id });
  if (info.menuItemId === 'beside') chrome.storage.session.set({ place: { origin: new URL(info.pageUrl).origin, tab: tab.id, at: Date.now() } });
  else chrome.storage.session.set({ picked: { text: String(info.selectionText || '').slice(0, 20000), at: Date.now() } });
});
// What somebody types is looked at only for a site that is allowed at this moment, whatever a page that is still open may send.
async function beside(text, origin) {
  if (!origin || !await chrome.permissions.contains({ origins: [`${origin}/*`] })) return {};
  own = (await chrome.storage.local.get('own')).own || null;
  return own ? ask({ do: 'write', text: String(text).slice(0, 5000) }) : {};
}
chrome.runtime.onMessage.addListener((m, from, reply) => {
  if (from.id !== chrome.runtime.id || !from.tab || m?.do !== 'write') return;
  beside(m.text, from.origin).then(reply, () => reply({})); return true;
});
