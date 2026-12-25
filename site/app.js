(function () {
  "use strict";

  var STORAGE_KEY = "roshi_music_locale";
  var SUPPORTED = ["en", "es", "fr", "de", "ja", "zh", "ko", "pt", "ar", "hi"];
  var RTL_LOCALES = { ar: true };

  var DICT = {
    en: {
      skip: "Skip to main content",
      navHome: "Home",
      navCaps: "Capabilities & Inference",
      navIntranet: "Intranet Jukebox",
      navSetup: "Setup & CLI",
      langLabel: "Language",
      btnQuickInstall: "Quick Install & MCP Config",
      btnInference: "Explore Song Inference",
      btnIntranet: "Intranet Shared Jukebox",
      hCaps: "Capabilities & 4-Stage Song Inference",
      hIntranet: "Share Music Control Across Your Intranet (LAN)",
      hSetup: "Setup, Multi-AI Hosts & CLI Reference"
    },
    es: {
      skip: "Ir al contenido principal",
      navHome: "Inicio",
      navCaps: "Capacidades e Inferencia",
      navIntranet: "Jukebox Intranet",
      navSetup: "Configuración y CLI",
      langLabel: "Idioma",
      btnQuickInstall: "Instalación rápida",
      btnInference: "Explorar Inferencia Musical",
      btnIntranet: "Jukebox Compartida",
      hCaps: "Capacidades e Inferencia de 4 Etapas",
      hIntranet: "Comparte Música en tu Intranet (LAN)",
      hSetup: "Configuración, Hosts Multi-IA y CLI"
    },
    fr: {
      skip: "Aller au contenu principal",
      navHome: "Accueil",
      navCaps: "Capacités & Inférence",
      navIntranet: "Jukebox Intranet",
      navSetup: "Installation & CLI",
      langLabel: "Langue",
      btnQuickInstall: "Installation rapide",
      btnInference: "Explorer l'inférence",
      btnIntranet: "Jukebox Partagé LAN",
      hCaps: "Capacités et Inférence en 4 Étapes",
      hIntranet: "Partagez la Musique sur votre Intranet (LAN)",
      hSetup: "Configuration, Hôtes Multi-IA et CLI"
    },
    de: {
      skip: "Zum Hauptinhalt springen",
      navHome: "Startseite",
      navCaps: "Fähigkeiten & Inferenz",
      navIntranet: "Intranet-Jukebox",
      navSetup: "Einrichtung & CLI",
      langLabel: "Sprache",
      btnQuickInstall: "Schnellinstallation",
      btnInference: "Song-Inferenz entdecken",
      btnIntranet: "Geteilte LAN-Jukebox",
      hCaps: "Fähigkeiten & 4-Stufen-Song-Inferenz",
      hIntranet: "Musiksteuerung im Intranet (LAN) teilen",
      hSetup: "Einrichtung, Multi-KI-Hosts & CLI"
    },
    ja: {
      skip: "メインコンテンツへ移動",
      navHome: "ホーム",
      navCaps: "機能と楽曲推論",
      navIntranet: "イントラネットジュークボックス",
      navSetup: "セットアップと CLI",
      langLabel: "言語",
      btnQuickInstall: "クイックインストール",
      btnInference: "楽曲推論を見る",
      btnIntranet: "共有 LAN ジュークボックス",
      hCaps: "機能と4段階楽曲推論エンジン",
      hIntranet: "イントラネット (LAN) で音楽操作を共有",
      hSetup: "セットアップと CLI リファレンス"
    },
    zh: {
      skip: "跳到主要内容",
      navHome: "首页",
      navCaps: "功能与歌曲推理",
      navIntranet: "局域网点歌台",
      navSetup: "安装与 CLI",
      langLabel: "语言",
      btnQuickInstall: "快速安装与配置",
      btnInference: "探索四阶段歌曲推理",
      btnIntranet: "共享局域网点歌台",
      hCaps: "功能与四阶段混合歌曲推理",
      hIntranet: "在局域网 (LAN) 中共享音乐控制",
      hSetup: "安装、多 AI 宿主与 CLI 参考"
    },
    ko: {
      skip: "본문으로 건너뛰기",
      navHome: "홈",
      navCaps: "기능 및 곡 추론",
      navIntranet: "인트라넷 주크박스",
      navSetup: "설정 및 CLI",
      langLabel: "언어",
      btnQuickInstall: "빠른 설치 및 MCP 설정",
      btnInference: "곡 추론 살펴보기",
      btnIntranet: "공유 LAN 주크박스",
      hCaps: "기능 및 4단계 곡 추론",
      hIntranet: "인트라넷 (LAN) 음악 제어 공유",
      hSetup: "설치, 멀티 AI 호스트 및 CLI"
    },
    pt: {
      skip: "Ir para o conteúdo principal",
      navHome: "Início",
      navCaps: "Recursos e Inferência",
      navIntranet: "Jukebox Intranet",
      navSetup: "Instalação e CLI",
      langLabel: "Idioma",
      btnQuickInstall: "Instalação rápida",
      btnInference: "Explorar Inferência Musical",
      btnIntranet: "Jukebox Compartilhada",
      hCaps: "Recursos e Inferência em 4 Etapas",
      hIntranet: "Compartilhe Controle de Música na Intranet (LAN)",
      hSetup: "Instalação, Hosts Multi-IA e CLI"
    },
    ar: {
      skip: "الانتقال إلى المحتوى الرئيسي",
      navHome: "الرئيسية",
      navCaps: "القدرات والاستنتاج",
      navIntranet: "مشغل الشبكة المحلية",
      navSetup: "الإعداد وسطر الأوامر",
      langLabel: "اللغة",
      btnQuickInstall: "التثبيت السريع",
      btnInference: "استكشاف استنتاج الأغاني",
      btnIntranet: "مشغل الشبكة المشترك",
      hCaps: "القدرات واستنتاج الأغاني من 4 مراحل",
      hIntranet: "مشاركة التحكم بالموسيقى عبر الشبكة المحلية",
      hSetup: "الإعداد ومضيفو الذكاء الاصطناعي و CLI"
    },
    hi: {
      skip: "मुख्य सामग्री पर जाएं",
      navHome: "होम",
      navCaps: "क्षमताएं और अनुमान",
      navIntranet: "इंट्रानेट ज्यूकबॉक्स",
      navSetup: "सेटअप और CLI",
      langLabel: "भाषा",
      btnQuickInstall: "त्वरित इंस्टॉल और MCP कॉन्फ़िग",
      btnInference: "गीत अनुमान देखें",
      btnIntranet: "इंट्रानेट साझा ज्यूकबॉक्स",
      hCaps: "क्षमताएं और 4-चरणीय गीत अनुमान",
      hIntranet: "अपने इंट्रानेट (LAN) पर संगीत नियंत्रण साझा करें",
      hSetup: "सेटअप, मल्टी-AI होस्ट और CLI संदर्भ"
    }
  };

  function normalizeLocale(tag) {
    if (!tag || typeof tag !== "string") return "";
    var clean = tag.trim();
    if (!clean) return "";
    try {
      if (typeof Intl !== "undefined" && Intl.Locale) {
        var loc = new Intl.Locale(clean);
        if (loc.language && SUPPORTED.indexOf(loc.language.toLowerCase()) !== -1) {
          return loc.language.toLowerCase();
        }
      }
    } catch (_) {}
    var base = clean.toLowerCase().split(/[-_]/)[0];
    return SUPPORTED.indexOf(base) !== -1 ? base : "";
  }

  function detectLocale() {
    try {
      var params = new URLSearchParams(window.location.search || "");
      var qp = normalizeLocale(params.get("lang"));
      if (qp) return qp;
    } catch (_) {}
    try {
      var saved = normalizeLocale(window.localStorage.getItem(STORAGE_KEY));
      if (saved) return saved;
    } catch (_) {}
    var langs = Array.isArray(navigator.languages) && navigator.languages.length
      ? navigator.languages
      : [navigator.language || "en"];
    for (var i = 0; i < langs.length; i += 1) {
      var matched = normalizeLocale(langs[i]);
      if (matched) return matched;
    }
    return "en";
  }

  function applyLocale(lang) {
    var code = normalizeLocale(lang) || "en";
    var tr = DICT[code] || DICT.en;
    document.documentElement.lang = code;
    document.documentElement.dir = RTL_LOCALES[code] ? "rtl" : "ltr";

    var sel = document.getElementById("roshiLangSelect");
    if (sel) {
      sel.value = code;
      sel.setAttribute("aria-label", tr.langLabel);
    }

    var nodes = document.querySelectorAll("[data-i18n]");
    for (var i = 0; i < nodes.length; i += 1) {
      var key = nodes[i].getAttribute("data-i18n");
      if (key && Object.prototype.hasOwnProperty.call(tr, key)) {
        nodes[i].textContent = tr[key];
      }
    }
    return code;
  }

  document.addEventListener("DOMContentLoaded", function () {
    applyLocale(detectLocale());

    var sel = document.getElementById("roshiLangSelect");
    if (sel) {
      sel.addEventListener("change", function (ev) {
        var next = applyLocale(ev.target.value);
        try { window.localStorage.setItem(STORAGE_KEY, next); } catch (_) {}
      });
    }

    var skip = document.querySelector("a.skip-link");
    if (skip) {
      skip.addEventListener("click", function () {
        var target = document.getElementById("main-content");
        if (target) target.focus();
      });
    }
  });
})();
