// YTPipeline client：貼到 Enhancer for YouTube™ 設定頁的 Custom script 欄位。
// 點擊播放器控制列的 Custom script 按鈕，就會把目前的影片送到 YTPipeline 視窗。
// 請勿開啟「自動執行」，否則每次開啟 YouTube 都會彈出視窗。
(function () {
    'use strict';

    // 改成你的 server 位址，結尾不要加斜線
    const SERVER = 'http://127.0.0.1:8080';

    // 選項介面由 server 提供，而不是直接畫在 YouTube 頁面上：
    // 這樣不受 YouTube 的 Trusted Types 與瀏覽器的 mixed content / 區域網路限制，
    // API token 也不會暴露給 youtube.com。
    const popup = window.open(
        SERVER + '/#url=' + encodeURIComponent(window.location.href),
        'ytpipeline',
        'width=560,height=860'
    );
    if (popup) {
        popup.focus();
    } else {
        alert('YTPipeline：請允許 youtube.com 開啟彈出式視窗。');
    }
})();
