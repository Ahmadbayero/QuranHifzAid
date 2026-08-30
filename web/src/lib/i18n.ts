// Lightweight i18n: detects device language once at load.
// Default: English. Switches to Arabic when the browser/OS language is Arabic.
// Quran verses (Arabic text shown for religious content) are always Arabic
// regardless of locale — only UI chrome is translated.

export type Locale = "en" | "ar";

function detectLocale(): Locale {
  if (typeof navigator === "undefined") return "en";
  const lang = (navigator.language || navigator.languages?.[0] || "en").toLowerCase();
  return lang.startsWith("ar") ? "ar" : "en";
}

export const locale: Locale = detectLocale();
export const isRTL = locale === "ar";

// --- Translation dictionaries -------------------------------------------------

const en = {
  app: {
    sessionJumpBlocked: "To jump to a distant position, stop the session and start a new one.",
    stop: "Stop",
    startReciting: "Start reciting",
    blurPage: "Blur page text",
    showPage: "Show page text",
    preparingLong: "Still preparing — microphone permissions...",
    preparingSession: "Preparing session...",
    connecting: "Connecting to server...",
    enablingMic: "Enabling microphone...",
    quotaExhaustedMessage:
      "Your minutes ran out during the session. Add hours or subscribe to keep reciting.",
  },
  verse: {
    startRecitingHint: "Start reciting and your position will be detected automatically",
    autoDetectTitle: "Recite from anywhere",
    autoDetectDescription: "Begin with a few words from any ayah. We'll find your position and open the correct Mushaf page.",
    verseActions: "Verse actions",
    playVerse: "Play",
    stopVerse: "Stop",
    copyVerse: "Copy",
    copiedVerse: "Copied",
    closeVerseActions: "Close verse actions",
    verseAudioFailed: "This verse audio could not be played. Please try again.",
    verseReciter: "Recitation by Sa'ud ash-Shuraym",
    selectVerses: "Select verses",
    selectSurahs: "Select surahs",
    selectingVerses: "Tap verses to select",
    selectingSurahs: "Tap a verse to select its surah",
    selectedCount: "{count} ayahs selected",
    playingSelection: "Playing {current} of {total}",
    playSelected: "Play all",
    cancelSelection: "Cancel selection",
    loadingPage: "Loading Mushaf page...",
    pageLoadError: "The Mushaf page could not be loaded.",
    previousPage: "Previous Mushaf page",
    nextPage: "Next Mushaf page",
    page: "Page",
    juz: "Juz",
  },
  state: {
    idle: "Idle",
    listening: "Listening...",
    detecting: "Locating position...",
    detectingMore: "Almost there — please recite a bit more",
    detectingRepeat: "Couldn't catch that — please repeat from the start of the verse",
    locked: "Tracking",
    correcting: "Correcting recitation...",
    lost: "Tracking lost — searching again",
    app_reciting: "App is reciting...",
  },
  modes: {
    label: "Session mode",
    normal: {
      label: "Muraja'ah",
      description: "Recite from anywhere — we follow you and catch mistakes.",
    },
    interactive: {
      label: "Interactive",
      description: "Take turns with the app, one ayah each.",
    },
    quiz: {
      label: "Quiz",
      description: "The app recites a random ayah from your chosen range — continue from memory.",
    },
    teacher: {
      label: "Teacher",
      description: "The app recites an ayah — repeat it exactly, and it moves on only when you get it right.",
    },
  },
  navigation: {
    label: "Mushaf navigation",
    mushaf: "Mushaf",
    modes: "Modes",
    chooseMode: "Choose a mode",
    chooseModeHint: "Reading is always available. Pick a mode only when you want a guided session.",
    closeModes: "Close mode chooser",
    modeGuide: "How the modes work",
  },
  readingSettings: {
    open: "Reading settings",
    close: "Close reading settings",
    title: "Reading settings",
    appearance: "Appearance",
    theme: "Theme",
    light: "Light",
    dark: "Dark",
    blur: "Blur Mushaf text",
    reciter: "Verse reciter",
  },
  settings: {
    title: "Session settings",
    autoDetect: "Detect my position automatically",
    chooseSurah: "Choose a surah",
    surah: "Surah",
    startAyah: "Start from ayah",
    whoStarts: "Who recites first?",
    userStarts: "I recite first",
    appStarts: "App recites first",
    rangeType: "Test me within",
    surahRange: "Surah range",
    juzRange: "Juz range",
    juz: "Juz",
    rangeFrom: "From",
    rangeTo: "To",
    passageLength: "Ayahs per round",
    ayahSingular: "ayah",
    ayahPlural: "ayahs",
    quizHint: "The app recites a random ayah from this range — continue for this many ayahs, then a new round begins.",
    teacherHint: "The app recites each ayah, then you repeat it. Get it right and the app recites the next one; slip up and you'll hear it again.",
    showVerse: "Show the verse while I recite (turn off to practice from memory)",
    invalidRange: "The start of the range must come before its end.",
    cancel: "Cancel",
    apply: "Apply settings",
    errors: {
      start_location_required: "Please choose a starting surah and ayah.",
      invalid_ayah: "Please choose a valid ayah for the selected surah.",
      invalid_range: "Please choose a valid range.",
    },
  },
  navigator: {
    title: "Choose a surah",
    back: "Back to Surahs",
    openHint: "Jump to a different surah",
    searchPlaceholder: "Search by name or number...",
    empty: "No surah matches your search.",
    juzTitle: "Choose a juz",
    juzSearchPlaceholder: "Search by number...",
    juzEmpty: "No juz matches your search.",
    ayahTitle: "Choose an ayah",
    ayahSearchPlaceholder: "Search by Arabic text or number...",
    ayahEmpty: "No ayah matches your search.",
  },
  turns: {
    yourTurn: "Your turn — recite the next ayah",
    yourTurnRepeat: "Your turn — repeat the ayah you just heard",
    appTurn: "App's turn",
    quizPrompt: "Listen, then continue from memory",
    teacherPrompt: "Listen carefully, then repeat the ayah",
    newRound: "New round",
    quranEnd: "You reached the end of the Qur'an — session complete.",
    audioFailed: "Recitation audio could not be played — continuing anyway.",
  },
  onboarding: {
    signIn: "Sign in",
    eyebrow: "Your personal Qur'an revision companion",
    title: "Keep your hifz strong — one recitation at a time.",
    subtitle: "Recite from memory while getMurajaah listens, follows your place, and helps you catch mistakes in real time.",
    cta: "Start revising free",
    ctaNote: "Built for hifz and muraja'ah",
    benefits: {
      listen: { title: "Recite naturally", description: "Start from anywhere and the app finds your place." },
      correct: { title: "Catch mistakes", description: "Get real-time help when your recitation slips." },
      practice: { title: "Practice your way", description: "Revise, take a quiz, or learn ayah by ayah." },
    },
    preview: {
      label: "Live recitation preview",
      listening: "Listening to your recitation",
      tracking: "Following verse by verse",
      live: "Live",
      surah: "Surah Ar-Rahman · 55:1–3",
      onTrack: "You're on track",
      onTrackDescription: "We'll let you know when something needs your attention.",
    },
    continue: "Continue",
    welcome: {
      subtitle:
        "Your personal companion for {hifz} and {murajaah} — recite from memory, and we'll listen and catch your mistakes in real time.",
      hifz: "Hifz",
      murajaah: "Muraja'ah",
      liveListening: "Live listening",
      mistakeDetection: "Mistake detection",
      aiReciter: "AI reciter",
      beginJourney: "Begin the journey",
      haveAccount: "I already have an account — sign in",
    },
    survey: {
      hifz: {
        question: "Have you memorized any of the Qur'an?",
        note: 'Allah says: "وَلَقَدْ يَسَّرْنَا ٱلْقُرْءَانَ لِلذِّكْرِ فَهَلْ مِن مُّدَّكِرٍۢ" — Surah Al-Qamar (54:17)',
        options: {
          all: { label: "Yes — the entire Qur'an", sub: "Alhamdulillah, may Allah preserve it in your heart" },
          part: { label: "Yes — parts of it", sub: "Juz' 'Amma, some surahs, or more" },
          none: { label: "Not yet — but I want to", sub: "Every hafidh started with a single verse" },
        },
      },
      murajaah: {
        question: "How is your Muraja'ah (revision) going?",
        note: 'The Prophet ﷺ said: "Keep refreshing your knowledge of the Qur\'an — for it escapes from memory more quickly than camels do from their ties." — Bukhari & Muslim',
        options: {
          struggle: { label: "I struggle to stay consistent", sub: "Life gets busy, and revision slips away" },
          sometimes: { label: "I revise sometimes", sub: "But without a real system or accountability" },
          steady: { label: "Alhamdulillah, it's steady", sub: "And I want to make it even stronger" },
        },
      },
      qiyam: {
        question: "Do you stand in Qiyam al-Layl (night prayer)?",
        note: 'The Prophet ﷺ said: "The best prayer after the obligatory prayer is the night prayer." — Sahih Muslim',
        options: {
          regular: { label: "Regularly", sub: "May Allah increase you in light" },
          sometimes: { label: "Sometimes", sub: "When I can find the strength" },
          not_yet: { label: "Not yet", sub: "But reciting well at night is a dream of mine" },
        },
      },
    },
    hadith: {
      title: "A sobering reminder",
      camel: {
        text: 'The parable of the companion of the Qur\'an is that of the owner of hobbled camels: {strong}if he keeps hold of them, he keeps them — but if he lets them loose, they escape.{/strong}',
        source: "Sahih al-Bukhari 5031 · Sahih Muslim 789",
      },
      forgetting: {
        text: 'The Qur\'an will say: {strong}"O Lord, I deprived him of his sleep at night, so let me intercede for him."{/strong} Then its intercession will be accepted.',
        source: "Musnad Ahmad 6626",
      },
      conclusion: "Memorizing is only half the journey. {strong}Protecting what you memorized is the other half.{/strong}",
      cta: "I want to protect my hifz",
    },
    pitch: {
      title: "Never revise alone again",
      subtitle:
        "No teacher available at 2 AM? No problem. Four ways to revise — pick whichever fits the moment.",
      features: {
        murajaah: { title: "Muraja'ah mode", desc: "Recite freely from anywhere — we follow every verse and catch every mistake." },
        interactive: { title: "Interactive mode", desc: "Take turns with the app, one ayah each — like reciting with a partner." },
        quiz: { title: "Quiz mode", desc: "The app recites a random ayah — you continue from memory. Test yourself." },
        teacher: { title: "Teacher mode", desc: "The app recites an ayah — repeat it exactly. It moves on only when you get it right." },
        night: { title: "Perfect for the night prayer", desc: "Solidify your hifz in the blessed hours of Qiyam al-Layl." },
      },
      cta: "Sounds good — let's go",
    },
    chrome: {
      title: "Open getMurajaah like an app",
      inAppWarning:
        "Instagram's browser blocks Google sign-in and cannot install the app. These one-time steps give you the full experience.",
      normalHint:
        "For the smoothest sign-in experience (especially with Google), we recommend opening this page in {chrome}.",
      step1: "Copy the getMurajaah link using the button below.",
      step2: "Tap Instagram's menu and choose “Open in browser” or “Open in Chrome.” If it is not shown, paste the link into Chrome or Safari.",
      step3: "Create your account, then sign in and start reciting.",
      step4: "Install it on your phone: choose “Add to Home Screen” from Safari's Share menu on iPhone, or “Install app” from Chrome's menu on Android.",
      back: "Back to welcome page",
      reopenHint: "In Chrome or Safari, tap “Start revising free” again.",
      copyLink: "Copy app link",
      copied: "Link copied!",
      ctaInApp: "Continue with email here",
      ctaNormal: "Continue to sign up",
    },
  },
  auth: {
    signinTitle: "Welcome back",
    signupTitle: "Start strengthening your hifz",
    signinSubtitle: "Sign in to continue your revision",
    signupSubtitle: "Create your account and start revising.",
    inAppHint: "You're browsing inside Instagram. Sign up with email below, or open this page in Safari or Chrome to use Google.",
    googleButton: "Continue with Google",
    or: "OR",
    email: "Email",
    password: "Password",
    signin: "Sign In",
    signup: "Sign Up",
    noAccount: "Don't have an account?",
    haveAccount: "Already have an account?",
    toggleSignup: "Sign up",
    toggleSignin: "Sign in",
    confirmTitle: "Confirm your email",
    confirmBody: "We sent a confirmation link to {email}. Please verify your email before signing in.",
    backToSignin: "Back to sign in",
    termsPrefix: "By continuing, you agree to our",
    terms: "Terms of Service",
    and: "and",
    privacy: "Privacy Policy",
  },
  guide: {
    title: "Welcome to getMurajaah",
    intro: "A quick guide before you begin — four modes to choose from.",
    recapTitle: "Four ways to revise",
    recap1Title: "Muraja'ah mode",
    recap1Desc: "Recite freely from anywhere — the app listens, follows you verse by verse, and catches every mistake.",
    recap2Title: "Interactive mode",
    recap2Desc: "Take turns with the app, one ayah each — like reciting with a partner.",
    recap3Title: "Quiz mode",
    recap3Desc: "The app recites a random ayah from your chosen range — you continue from memory.",
    recap4Title: "Teacher mode",
    recap4Desc: "The app recites each ayah, then you repeat it. Get it right and it moves on; slip up and you'll hear it again.",
    tipsTitle: "Two important tips",
    tip1Title: "Let it lock on first",
    tip1Desc: "Before putting your phone down, recite a few verses and wait until the status shows {tracking}. That means the app has locked onto your position and is following you.",
    tip2Title: "Switching surah? Restart the session",
    tip2Desc: "The app can't jump far mid-session. If you want to move to a different surah or part of the Qur'an, stop the session and start a fresh one.",
    cta: "Got it — start reciting",
  },
};

const ar: typeof en = {
  app: {
    sessionJumpBlocked: "للانتقال إلى موضع بعيد، أوقف الجلسة وابدأ جلسة جديدة.",
    stop: "إيقاف",
    startReciting: "ابدأ التلاوة",
    blurPage: "تمويه نص الصفحة",
    showPage: "إظهار نص الصفحة",
    preparingLong: "لا يزال قيد التحضير — تحقق من أذونات الميكروفون...",
    preparingSession: "جارٍ تحضير الجلسة...",
    connecting: "جارٍ الاتصال بالخادم...",
    enablingMic: "جارٍ تفعيل الميكروفون...",
    quotaExhaustedMessage: "نفدت دقائقك أثناء الجلسة. أضف ساعات أو اشترك لمواصلة التلاوة.",
  },
  verse: {
    startRecitingHint: "ابدأ التلاوة وسيتم التعرف على موضعك تلقائياً",
    autoDetectTitle: "اتلُ من أي موضع",
    autoDetectDescription: "ابدأ ببضع كلمات من أي آية، وسنتعرف على موضعك ونفتح صفحة المصحف الصحيحة.",
    verseActions: "خيارات الآية",
    playVerse: "تشغيل",
    stopVerse: "إيقاف",
    copyVerse: "نسخ",
    copiedVerse: "تم النسخ",
    closeVerseActions: "إغلاق خيارات الآية",
    verseAudioFailed: "تعذر تشغيل تلاوة هذه الآية. حاول مرة أخرى.",
    verseReciter: "تلاوة الشيخ سعود الشريم",
    selectVerses: "تحديد آيات",
    selectSurahs: "تحديد سور",
    selectingVerses: "اضغط على الآيات لتحديدها",
    selectingSurahs: "اضغط على آية لتحديد سورتها",
    selectedCount: "تم تحديد {count} آية",
    playingSelection: "تشغيل {current} من {total}",
    playSelected: "تشغيل الكل",
    cancelSelection: "إلغاء التحديد",
    loadingPage: "جارٍ تحميل صفحة المصحف...",
    pageLoadError: "تعذر تحميل صفحة المصحف.",
    previousPage: "صفحة المصحف السابقة",
    nextPage: "صفحة المصحف التالية",
    page: "صفحة",
    juz: "الجزء",
  },
  state: {
    idle: "في الانتظار",
    listening: "يستمع...",
    detecting: "يبحث عن الموضع...",
    detectingMore: "كاد يتضح الموضع — تابع التلاوة قليلاً",
    detectingRepeat: "لم نلتقط ذلك — أعد التلاوة من بداية الآية",
    locked: "قيد التتبع",
    correcting: "تصحيح التلاوة...",
    lost: "فقد التتبع — يعيد البحث",
    app_reciting: "التطبيق يتلو...",
  },
  modes: {
    label: "نمط الجلسة",
    normal: {
      label: "مراجعة",
      description: "اتلُ من أي موضع — نتابعك ونلتقط الأخطاء.",
    },
    interactive: {
      label: "تفاعلي",
      description: "تناوب مع التطبيق آيةً بآية.",
    },
    quiz: {
      label: "اختبار",
      description: "يتلو التطبيق آية عشوائية من النطاق الذي تختاره — أكمل من حفظك.",
    },
    teacher: {
      label: "المعلّم",
      description: "يتلو التطبيق آية — كرّرها تماماً كما سمعتها، ولا ينتقل للآية التالية إلا عند إتقانها.",
    },
  },
  navigation: {
    label: "التنقل في المصحف",
    mushaf: "المصحف",
    modes: "الأنماط",
    chooseMode: "اختر نمطاً",
    chooseModeHint: "القراءة متاحة دائماً. اختر نمطاً فقط عندما تريد جلسة موجهة.",
    closeModes: "إغلاق قائمة الأنماط",
    modeGuide: "كيف تعمل الأنماط؟",
  },
  readingSettings: {
    open: "إعدادات القراءة",
    close: "إغلاق إعدادات القراءة",
    title: "إعدادات القراءة",
    appearance: "المظهر",
    theme: "السمة",
    light: "فاتح",
    dark: "داكن",
    blur: "تمويه نص المصحف",
    reciter: "قارئ الآيات",
  },
  settings: {
    title: "إعدادات الجلسة",
    autoDetect: "التعرّف على موضعي تلقائياً",
    chooseSurah: "اختر سورة",
    surah: "السورة",
    startAyah: "ابدأ من الآية",
    whoStarts: "من يبدأ التلاوة؟",
    userStarts: "أبدأ أنا",
    appStarts: "يبدأ التطبيق",
    rangeType: "اختبرني في",
    surahRange: "نطاق سور",
    juzRange: "نطاق أجزاء",
    juz: "الجزء",
    rangeFrom: "من",
    rangeTo: "إلى",
    passageLength: "عدد الآيات في الجولة",
    ayahSingular: "آية",
    ayahPlural: "آيات",
    quizHint: "يتلو التطبيق آية عشوائية من هذا النطاق — أكمل بهذا العدد من الآيات، ثم تبدأ جولة جديدة.",
    teacherHint: "يتلو التطبيق كل آية، ثم تكرّرها أنت. إن أتقنتها تلو لك الآية التالية، وإن تعثّرت سمعتها من جديد.",
    showVerse: "أظهر الآية أثناء تلاوتي (أطفئها للتدريب من الحفظ)",
    invalidRange: "يجب أن تكون بداية النطاق قبل نهايته.",
    cancel: "إلغاء",
    apply: "تطبيق الإعدادات",
    errors: {
      start_location_required: "اختر السورة والآية للبدء.",
      invalid_ayah: "اختر آية صحيحة للسورة المحددة.",
      invalid_range: "اختر نطاقاً صحيحاً.",
    },
  },
  navigator: {
    title: "اختر سورة",
    back: "العودة إلى السور",
    openHint: "انتقل إلى سورة أخرى",
    searchPlaceholder: "ابحث بالاسم أو الرقم...",
    empty: "لا توجد سورة مطابقة لبحثك.",
    juzTitle: "اختر جزء",
    juzSearchPlaceholder: "ابحث بالرقم...",
    juzEmpty: "لا يوجد جزء مطابق لبحثك.",
    ayahTitle: "اختر آية",
    ayahSearchPlaceholder: "ابحث بنص الآية أو الرقم...",
    ayahEmpty: "لا توجد آية مطابقة لبحثك.",
  },
  turns: {
    yourTurn: "دورك — اتلُ الآية التالية",
    yourTurnRepeat: "دورك — كرّر الآية التي سمعتها للتو",
    appTurn: "دور التطبيق",
    quizPrompt: "استمع ثم أكمل من حفظك",
    teacherPrompt: "استمع جيداً ثم كرّر الآية",
    newRound: "جولة جديدة",
    quranEnd: "بلغت ختام القرآن — اكتملت الجلسة.",
    audioFailed: "تعذّر تشغيل صوت التلاوة — سنكمل على أي حال.",
  },
  onboarding: {
    signIn: "تسجيل الدخول",
    eyebrow: "رفيقك الشخصي لمراجعة القرآن",
    title: "ثبّت حفظك — تلاوةً بعد تلاوة.",
    subtitle: "اتلُ من حفظك بينما يستمع إليك getMurajaah، ويتابع موضعك، ويساعدك على تدارك الأخطاء فوراً.",
    cta: "ابدأ المراجعة مجاناً",
    ctaNote: "صُمّم للحفظ والمراجعة",
    benefits: {
      listen: { title: "اتلُ بطبيعتك", description: "ابدأ من أي موضع وسيعثر التطبيق على مكانك." },
      correct: { title: "تدارك الأخطاء", description: "احصل على مساعدة فورية عندما تتعثر في التلاوة." },
      practice: { title: "تدرّب بطريقتك", description: "راجع، أو اختبر نفسك، أو تعلّم آيةً آية." },
    },
    preview: {
      label: "معاينة التلاوة المباشرة",
      listening: "نستمع إلى تلاوتك",
      tracking: "نتابعك آيةً بآية",
      live: "مباشر",
      surah: "سورة الرحمن · ١–٣",
      onTrack: "تلاوتك صحيحة",
      onTrackDescription: "سننبّهك عندما يحتاج شيءٌ إلى انتباهك.",
    },
    continue: "متابعة",
    welcome: {
      subtitle:
        "رفيقك الشخصي في {hifz} و{murajaah} — اتلُ من حفظك، ونحن نستمع ونلتقط أخطاءك في الوقت الحقيقي.",
      hifz: "الحفظ",
      murajaah: "المراجعة",
      liveListening: "استماع مباشر",
      mistakeDetection: "كشف الأخطاء",
      aiReciter: "قارئ ذكي",
      beginJourney: "ابدأ الرحلة",
      haveAccount: "لدي حساب بالفعل — تسجيل الدخول",
    },
    survey: {
      hifz: {
        question: "هل حفظت شيئاً من القرآن؟",
        note: 'يقول الله: "وَلَقَدْ يَسَّرْنَا الْقُرْآنَ لِلذِّكْرِ فَهَلْ مِن مُّدَّكِرٍ" — سورة القمر (54:17)',
        options: {
          all: { label: "نعم — القرآن كاملاً", sub: "الحمد لله، حفظه الله في قلبك" },
          part: { label: "نعم — أجزاء منه", sub: "جزء عمّ، بعض السور، أو أكثر" },
          none: { label: "ليس بعد — ولكن أريد ذلك", sub: "كل حافظ بدأ بآية واحدة" },
        },
      },
      murajaah: {
        question: "كيف تسير مراجعتك؟",
        note: 'قال النبي ﷺ: "تَعَاهَدُوا هَذَا الْقُرْآنَ، فَوَالَّذِي نَفْسُ مُحَمَّدٍ بِيَدِهِ، لَهُوَ أَشَدُّ تَفَصِّيًا مِنَ الْإِبِلِ فِي عُقُلِهَا" — صحيح البخاري ٥٠٣٣',
        options: {
          struggle: { label: "أكافح للاستمرار", sub: "تنشغل الحياة وتسرب المراجعة" },
          sometimes: { label: "أراجع أحياناً", sub: "ولكن دون نظام حقيقي أو محاسبة" },
          steady: { label: "الحمد لله، ثابتة", sub: "وأريد أن أجعلها أقوى" },
        },
      },
      qiyam: {
        question: "هل تُصلّي قيام الليل؟",
        note: 'قال النبي ﷺ: "أَفْضَلُ الصَّلَاةِ بَعْدَ الْفَرِيضَةِ صَلَاةُ اللَّيْلِ" — صحيح مسلم',
        options: {
          regular: { label: "بانتظام", sub: "زادك الله نوراً" },
          sometimes: { label: "أحياناً", sub: "حين أجد القوة" },
          not_yet: { label: "ليس بعد", sub: "ولكن التلاوة في الليل حلمٌ لي" },
        },
      },
    },
    hadith: {
      title: "تذكيرٌ رادِع",
      camel: {
        text: 'إِنَّمَا مَثَلُ صَاحِبِ الْقُرْآنِ كَمَثَلِ صَاحِبِ الْعِقَةِ الْمُعْقَلَةِ: {strong}إِنْ وَقَى عَلَيْهَا أَمْسَكَهَا، وَإِنْ أَرْسَلَهَا ذَهَبَتْ.{/strong}',
        source: "صحيح البخاري 5031 · صحيح مسلم 789",
      },
      forgetting: {
        text: 'يَقُولُ الْقُرْآنُ: {strong}«يَا رَبِّ، حَرَمْتُهُ نَوْمَهُ بِاللَّيْلِ، فَشَفِّعْنِي فِيهِ»{/strong}، فَيُشَفَّعُ.',
        source: "مسند أحمد ٦٦٢٦",
      },
      conclusion: "حفظ القرآن نصف الطريق. {strong}وصون ما حفظت هو النصف الآخر.{/strong}",
      cta: "أريد أن أصون حفظي",
    },
    pitch: {
      title: "لا تراجع وحدك بعد اليوم",
      subtitle:
        "لا يوجد معلّم في الثانية فجراً؟ لا بأس. أربع طرق للمراجعة — اختر ما يناسب اللحظة.",
      features: {
        murajaah: { title: "نمط المراجعة", desc: "اتلُ بحرية من أي موضع — نتابع كل آية ونلتقط كل خطأ." },
        interactive: { title: "النمط التفاعلي", desc: "تناوب مع التطبيق آيةً بآية — كأنك تقرأ مع رفيق." },
        quiz: { title: "نمط الاختبار", desc: "يتلو التطبيق آيةً عشوائية — أكمل من حفظك. اختبر نفسك." },
        teacher: { title: "نمط المعلّم", desc: "يتلو التطبيق آية — كرّرها تماماً. لا ينتقل للآية التالية إلا عند إتقانها." },
        night: { title: "مثالي لقيام الليل", desc: "ثبّت حفظك في ساعات قيام الليل المباركة." },
      },
      cta: "جيد — لنبدأ",
    },
    chrome: {
      title: "افتح getMurajaah كتطبيق",
      inAppWarning:
        "متصفح إنستغرام يمنع تسجيل الدخول عبر جوجل ولا يستطيع تثبيت التطبيق. اتبع هذه الخطوات مرة واحدة للحصول على التجربة الكاملة.",
      normalHint: "لتجربة تسجيل دخول أسلس (خصوصاً مع جوجل)، ننصح بفتح هذه الصفحة في {chrome}.",
      step1: "انسخ رابط getMurajaah باستخدام الزر أدناه.",
      step2: "اضغط قائمة إنستغرام واختر «فتح في المتصفح» أو «فتح في كروم». إن لم يظهر الخيار، الصق الرابط في كروم أو سفاري.",
      step3: "أنشئ حسابك، ثم سجّل الدخول وابدأ التلاوة.",
      step4: "ثبّته على هاتفك: اختر «إضافة إلى الشاشة الرئيسية» من قائمة المشاركة في سفاري على آيفون، أو «تثبيت التطبيق» من قائمة كروم على أندرويد.",
      back: "العودة إلى صفحة الترحيب",
      reopenHint: "في كروم أو سفاري، اضغط «ابدأ المراجعة مجاناً» مرة أخرى.",
      copyLink: "نسخ رابط التطبيق",
      copied: "تم نسخ الرابط!",
      ctaInApp: "المتابعة هنا بالبريد الإلكتروني",
      ctaNormal: "المتابعة إلى التسجيل",
    },
  },
  auth: {
    signinTitle: "مرحباً بعودتك",
    signupTitle: "ابدأ بتثبيت حفظك",
    signinSubtitle: "سجّل الدخول لمتابعة مراجعتك",
    signupSubtitle: "أنشئ حسابك وابدأ المراجعة.",
    inAppHint: "أنت تتصفح داخل إنستغرام. سجّل بالبريد الإلكتروني أدناه، أو افتح الصفحة في سفاري أو كروم لاستخدام جوجل.",
    googleButton: "المتابعة عبر جوجل",
    or: "أو",
    email: "البريد الإلكتروني",
    password: "كلمة المرور",
    signin: "تسجيل الدخول",
    signup: "إنشاء حساب",
    noAccount: "ليس لديك حساب؟",
    haveAccount: "لديك حساب بالفعل؟",
    toggleSignup: "أنشئ حساباً",
    toggleSignin: "سجّل الدخول",
    confirmTitle: "أكّد بريدك الإلكتروني",
    confirmBody: "أرسلنا رابط تأكيد إلى {email}. يرجى التحقق من بريدك قبل تسجيل الدخول.",
    backToSignin: "العودة لتسجيل الدخول",
    termsPrefix: "بالمتابعة، فإنك توافق على",
    terms: "شروط الخدمة",
    and: "و",
    privacy: "سياسة الخصوصية",
  },
  guide: {
    title: "مرحباً بك في getMurajaah",
    intro: "دليلٌ سريع قبل أن تبدأ — أربعة أنماط للاختيار من بينها.",
    recapTitle: "أربع طرق للمراجعة",
    recap1Title: "نمط المراجعة",
    recap1Desc: "اتلُ بحرية من أي موضع — يستمع التطبيق، ويتبعك آيةً بآية، ويلتقط كل خطأ.",
    recap2Title: "النمط التفاعلي",
    recap2Desc: "تناوب مع التطبيق آيةً بآية — كأنك تقرأ مع رفيق.",
    recap3Title: "نمط الاختبار",
    recap3Desc: "يتلو التطبيق آيةً عشوائية من النطاق الذي تختاره — أكمل من حفظك.",
    recap4Title: "نمط المعلّم",
    recap4Desc: "يتلو التطبيق كل آية، ثم تكرّرها أنت. إن أتقنتها ينتقل للآية التالية، وإن تعثّرت سمعتها من جديد.",
    tipsTitle: "نصيحتان مهمّتان",
    tip1Title: "دعه يثبّت الموضع أولاً",
    tip1Desc: "قبل أن تضع هاتفك، اتلِ بعض الآيات وانتظر حتى تظهر الحالة {tracking}. ذلك يعني أن التطبيق ثبّت موضعك ويتبعك.",
    tip2Title: "تريد تغيير السورة؟ أعد الجلسة",
    tip2Desc: "لا يستطيع التطبيق القفز بعيداً في أثناء الجلسة. إذا أردت الانتقال إلى سورة أو جزء آخر، أوقف الجلسة وابدأ جلسة جديدة.",
    cta: "فهمت — ابدأ التلاوة",
  },
};

const dictionaries: Record<Locale, typeof en> = { en, ar };

// --- Resolver -----------------------------------------------------------------

type Path = readonly (string | number)[];

function resolve(obj: unknown, path: Path): unknown {
  return path.reduce<unknown>((acc, key) => {
    if (acc && typeof acc === "object" && key in (acc as Record<string, unknown>)) {
      return (acc as Record<string, unknown>)[key as string];
    }
    return undefined;
  }, obj);
}

// Replaces {placeholder} tokens and {strong}...{/strong} emphasis spans.
function interpolate(
  template: string,
  vars?: Record<string, string>,
): { text: string; emphasis: boolean }[] {
  const parts: { text: string; emphasis: boolean }[] = [];
  let emphasis = false;
  // Split on {strong}, {/strong}, and {var} tokens.
  const tokenRe = /\{(\/?strong|[a-zA-Z_]+)\}/g;
  let last = 0;
  let match: RegExpExecArray | null;
  while ((match = tokenRe.exec(template)) !== null) {
    if (match.index > last) {
      parts.push({ text: template.slice(last, match.index), emphasis });
    }
    const token = match[1];
    if (token === "strong") {
      emphasis = true;
    } else if (token === "/strong") {
      emphasis = false;
    } else if (vars && token in vars) {
      parts.push({ text: vars[token] ?? "", emphasis });
    } else {
      parts.push({ text: match[0], emphasis });
    }
    last = tokenRe.lastIndex;
  }
  if (last < template.length) {
    parts.push({ text: template.slice(last), emphasis });
  }
  return parts;
}

export interface InterpolatedPart {
  text: string;
  emphasis: boolean;
}

export function tParts(path: Path, vars?: Record<string, string>): InterpolatedPart[] {
  const value = resolve(dictionaries[locale], path);
  if (typeof value !== "string") {
    if (import.meta.env.DEV) {
      console.warn(`[i18n] missing key: ${path.join(".")}`);
    }
    return [{ text: path.join("."), emphasis: false }];
  }
  return interpolate(value, vars);
}

export function t(path: Path, vars?: Record<string, string>): string {
  return tParts(path, vars)
    .map((p) => p.text)
    .join("");
}
