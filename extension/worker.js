'use strict';
// The panel sees a page only through what somebody selects and sends to it with this menu. It has no right to read pages.
chrome.runtime.onInstalled.addListener(() => chrome.contextMenus.create({ id: 'look', title: 'What do we know about “%s”?', contexts: ['selection'] }));
chrome.sidePanel.setPanelBehavior({ openPanelOnActionClick: true });
chrome.contextMenus.onClicked.addListener((info, tab) => { chrome.sidePanel.open({ tabId: tab.id }); chrome.storage.session.set({ picked: { text: String(info.selectionText || '').slice(0, 20000), at: Date.now() } }); });
