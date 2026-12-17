// 拡張機能アイコンのクリックで、対象タブのIDを渡して独立したポップアップウインドウを開く。
// （標準のアクションポップアップは高さが最大600pxに制限され、全要素を表示できないため）
chrome.action.onClicked.addListener((tab) => {
  chrome.windows.create({
    url: chrome.runtime.getURL(`popup.html?tabId=${tab.id}`),
    type: "popup",
    width: 440,
    height: 600,
  });
});
