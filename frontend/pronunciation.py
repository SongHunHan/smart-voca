from __future__ import annotations

from html import escape

import streamlit.components.v1 as components


_BUTTON_HTML = """
<!doctype html>
<html lang="ko">
<head>
  <meta charset="utf-8">
  <style>
    body { margin: 0; background: transparent; font-family: sans-serif; }
    button {
      box-sizing: border-box; width: 100%; min-height: 40px; padding: 6px 10px;
      border: 1px solid #d5d7dc; border-radius: 8px; background: #fff;
      color: #31333f; font: inherit; font-size: 16px; cursor: pointer;
    }
    button:hover:not(:disabled) { border-color: #ff4b4b; color: #ff4b4b; }
    button:focus-visible { outline: 2px solid #ff4b4b; outline-offset: -3px; }
    button:disabled { cursor: not-allowed; opacity: 0.6; }
    #status { margin: 4px 0 0; color: #b42318; font-size: 12px; line-height: 16px; }
    @media (prefers-color-scheme: dark) {
      button { background: #0e1117; border-color: #555761; color: #fafafa; }
      #status { color: #ff9b9b; }
    }
  </style>
</head>
<body>
  <button id="listen" type="button" data-word="__WORD__"
          aria-label="__WORD__ 영어 발음 듣기" aria-describedby="status">🔊 듣기</button>
  <p id="status" role="status" aria-live="polite"></p>
  <script>
    const button = document.getElementById("listen");
    const status = document.getElementById("status");
    const synth = window.speechSynthesis;
    // Keep the active utterance alive and ignore events from earlier playback.
    let activeUtterance = null;

    if (!synth || typeof window.SpeechSynthesisUtterance !== "function") {
      button.disabled = true;
      status.textContent = "듣기 미지원";
      status.title = "이 브라우저는 듣기를 지원하지 않습니다.";
    } else {
      // Some browsers load their voice list asynchronously after the first call.
      synth.getVoices();
      button.addEventListener("click", () => {
        const utterance = new SpeechSynthesisUtterance(button.dataset.word);
        const voices = synth.getVoices();
        const voice = voices.find(item => item.default && item.lang.toLowerCase() === "en-us")
          || voices.find(item => item.lang.toLowerCase() === "en-us")
          || voices.find(item => item.default && /^en(?:-|$)/i.test(item.lang))
          || voices.find(item => /^en(?:-|$)/i.test(item.lang));
        utterance.lang = voice ? voice.lang : "en-US";
        if (voice) utterance.voice = voice;
        utterance.rate = 0.9;

        activeUtterance = utterance;
        status.textContent = "";
        status.removeAttribute("title");
        button.setAttribute("aria-busy", "true");
        utterance.onend = () => {
          if (activeUtterance !== utterance) return;
          activeUtterance = null;
          button.removeAttribute("aria-busy");
        };
        utterance.onerror = event => {
          if (activeUtterance !== utterance) return;
          activeUtterance = null;
          button.removeAttribute("aria-busy");
          if (event.error !== "canceled" && event.error !== "interrupted") {
            status.textContent = "다시 눌러주세요.";
            status.title = "발음을 재생하지 못했습니다. 다시 눌러주세요.";
          }
        };
        try {
          synth.cancel();
          synth.resume();
          synth.speak(utterance);
        } catch (error) {
          activeUtterance = null;
          button.removeAttribute("aria-busy");
          status.textContent = "다시 눌러주세요.";
          status.title = "발음을 재생하지 못했습니다. 다시 눌러주세요.";
        }
      });
    }
  </script>
</body>
</html>
"""


def build_pronunciation_html(word: str) -> str:
    return _BUTTON_HTML.replace("__WORD__", escape(word, quote=True))


def render_pronunciation_button(word: str) -> None:
    components.html(build_pronunciation_html(word), height=80, scrolling=False)
