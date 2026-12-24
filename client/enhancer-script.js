// YTPipeline client: paste into the Custom script field in the Enhancer for YouTube™ options.
// Clicking the Custom script button in the player controls sends the current video
// to the YTPipeline window.
// Do not enable automatic execution, or the window opens every time YouTube loads.
(function () {
    'use strict';

    // Change to your server address, without a trailing slash
    const SERVER = 'http://127.0.0.1:8080';

    // The options UI is served by the server instead of being drawn on the YouTube page.
    // This avoids YouTube's Trusted Types and the browser's mixed content and local
    // network restrictions, and keeps the API token away from youtube.com.
    const popup = window.open(
        SERVER + '/#url=' + encodeURIComponent(window.location.href),
        'ytpipeline',
        'width=560,height=560'
    );
    if (popup) {
        popup.focus();
    } else {
        const messages = {
            en: 'YTPipeline: please allow pop-ups from youtube.com.',
            ja: 'YTPipeline：youtube.com のポップアップを許可してください。',
            zh: 'YTPipeline：請允許 youtube.com 開啟彈出式視窗。',
        };
        alert(messages[navigator.language.slice(0, 2)] || messages.en);
    }
})();
