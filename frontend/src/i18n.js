// Interface translations. The English text is the key; anything missing is shown in English.
// Only the interface is translated: skill names and quiz questions come from the database.
import { createContext, useContext } from 'react'

export const LANGUAGES = { english: 'English', hindi: 'हिन्दी', tamil: 'தமிழ்' }
export const LOCALES = { english: 'en', hindi: 'hi', tamil: 'ta' }

// English: [Hindi, Tamil]
const STRINGS = {
  // header
  'Skill tree': ['कौशल वृक्ष', 'திறன் மரம்'],
  'Sessions': ['सत्र', 'அமர்வுகள்'],
  'Profile': ['प्रोफ़ाइल', 'சுயவிவரம்'],
  'Review': ['समीक्षा', 'மதிப்பாய்வு'],
  'admin': ['एडमिन', 'நிர்வாகி'],
  'Log out': ['लॉग आउट', 'வெளியேறு'],
  'Language': ['भाषा', 'மொழி'],
  'Switch to dark mode': ['डार्क मोड चालू करें', 'இருண்ட பயன்முறைக்கு மாற்று'],
  'Switch to light mode': ['लाइट मोड चालू करें', 'ஒளி பயன்முறைக்கு மாற்று'],
  'Loading…': ['लोड हो रहा है…', 'ஏற்றப்படுகிறது…'],

  // log in and sign-up
  'Create your account': ['अपना खाता बनाएँ', 'உங்கள் கணக்கை உருவாக்கவும்'],
  'Log in': ['लॉग इन करें', 'உள்நுழை'],
  'Sign up': ['साइन अप करें', 'பதிவு செய்'],
  'Name': ['नाम', 'பெயர்'],
  'Email': ['ईमेल', 'மின்னஞ்சல்'],
  'Password': ['पासवर्ड', 'கடவுச்சொல்'],
  'I agree that my quiz results and progress are stored and shown only to me and my session partners.': [
    'मैं सहमत हूँ कि मेरे क्विज़ परिणाम और प्रगति सहेजे जाएँ और केवल मुझे तथा मेरे सत्र साथियों को दिखाए जाएँ।',
    'எனது வினாடி வினா முடிவுகளும் முன்னேற்றமும் சேமிக்கப்பட்டு, எனக்கும் எனது அமர்வுத் துணைவர்களுக்கும் மட்டுமே காட்டப்படுவதை ஏற்கிறேன்.',
  ],
  'Already have an account?': ['पहले से खाता है?', 'ஏற்கனவே கணக்கு உள்ளதா?'],
  'New here?': ['नए हैं?', 'புதியவரா?'],
  'Create an account': ['खाता बनाएँ', 'கணக்கை உருவாக்கு'],
  'wrong email or password': ['ईमेल या पासवर्ड गलत है', 'தவறான மின்னஞ்சல் அல்லது கடவுச்சொல்'],
  'that email is already registered': ['यह ईमेल पहले से पंजीकृत है', 'இந்த மின்னஞ்சல் ஏற்கனவே பதிவு செய்யப்பட்டுள்ளது'],
  'enter a valid email address': ['मान्य ईमेल पता दर्ज करें', 'சரியான மின்னஞ்சல் முகவரியை உள்ளிடவும்'],
  'enter your name': ['अपना नाम दर्ज करें', 'உங்கள் பெயரை உள்ளிடவும்'],

  // profile
  'Your profile': ['आपकी प्रोफ़ाइल', 'உங்கள் சுயவிவரம்'],
  'Education level': ['शिक्षा स्तर', 'கல்வி நிலை'],
  'e.g. B.Tech CSE, year 2': ['जैसे B.Tech CSE, दूसरा वर्ष', 'எ.கா. B.Tech CSE, 2ஆம் ஆண்டு'],
  'Languages': ['भाषाएँ', 'மொழிகள்'],
  'choose at least one language': ['कम से कम एक भाषा चुनें', 'குறைந்தது ஒரு மொழியைத் தேர்ந்தெடுக்கவும்'],
  'When are you free?': ['आप कब खाली हैं?', 'நீங்கள் எப்போது ஓய்வாக இருக்கிறீர்கள்?'],
  'Mon': ['सोम', 'திங்.'],
  'Tue': ['मंगल', 'செவ்.'],
  'Wed': ['बुध', 'புத.'],
  'Thu': ['गुरु', 'வியா.'],
  'Fri': ['शुक्र', 'வெள்.'],
  'Sat': ['शनि', 'சனி'],
  'Sun': ['रवि', 'ஞாயி.'],
  'Morning': ['सुबह', 'காலை'],
  'Afternoon': ['दोपहर', 'மதியம்'],
  'Evening': ['शाम', 'மாலை'],
  'Skills I can teach': ['जो कौशल मैं सिखा सकता/सकती हूँ', 'நான் கற்பிக்கக்கூடிய திறன்கள்'],
  'Skills I want to learn': ['जो कौशल मैं सीखना चाहता/चाहती हूँ', 'நான் கற்க விரும்பும் திறன்கள்'],
  'Skill': ['कौशल', 'திறன்'],
  'Level': ['स्तर', 'நிலை'],
  'Take quiz': ['क्विज़ दें', 'வினாடி வினா எழுது'],
  'Remove': ['हटाएँ', 'நீக்கு'],
  'Add skill': ['कौशल जोड़ें', 'திறனைச் சேர்'],
  '1 Beginner': ['1 शुरुआती', '1 தொடக்கநிலை'],
  '5 Expert': ['5 विशेषज्ञ', '5 நிபுணர்'],
  'Comfortable': ['सहज', 'பரிச்சயம்'],
  'Confident': ['आत्मविश्वासी', 'நம்பிக்கை'],
  'Expert': ['विशेषज्ञ', 'நிபுணர்'],
  'You can only teach a skill at 85% mastery: take its quiz (prerequisites first) before adding it here.': [
    'कोई कौशल सिखाने के लिए 85% महारत ज़रूरी है: यहाँ जोड़ने से पहले उसका क्विज़ दें (पहले पूर्वापेक्षाओं का)।',
    '85% தேர்ச்சி இருந்தால் மட்டுமே ஒரு திறனைக் கற்பிக்க முடியும்: இங்கே சேர்க்கும் முன் அதன் வினாடி வினாவை எழுதுங்கள் (முன்தேவைகள் முதலில்).',
  ],
  'Open the skill tree': ['कौशल वृक्ष खोलें', 'திறன் மரத்தைத் திற'],
  'Saved.': ['सहेजा गया।', 'சேமிக்கப்பட்டது.'],
  'Save profile': ['प्रोफ़ाइल सहेजें', 'சுயவிவரத்தைச் சேமி'],

  // skill tree
  'Prerequisites are on the left. Click a skill to see what you need first.': [
    'पूर्वापेक्षाएँ बाईं ओर हैं। पहले क्या चाहिए, यह देखने के लिए किसी कौशल पर क्लिक करें।',
    'முன்தேவைகள் இடப்புறம் உள்ளன. முதலில் என்ன தேவை என்பதைக் காண ஒரு திறனைச் சொடுக்கவும்.',
  ],
  'Mastery comes from quizzes: pick a skill and take its placement quiz.': [
    'महारत क्विज़ से मिलती है: कोई कौशल चुनें और उसका प्लेसमेंट क्विज़ दें।',
    'தேர்ச்சி வினாடி வினாக்களிலிருந்து வருகிறது: ஒரு திறனைத் தேர்ந்து அதன் நிலையறி வினாடி வினாவை எழுதுங்கள்.',
  ],
  'Mastered ({percent}+)': ['महारत हासिल ({percent}+)', 'தேர்ச்சி பெற்றது ({percent}+)'],
  'In progress': ['जारी है', 'நடப்பில்'],
  'Not started': ['शुरू नहीं हुआ', 'தொடங்கவில்லை'],
  'Your goal': ['आपका लक्ष्य', 'உங்கள் இலக்கு'],
  '{name}, mastery {percent}': ['{name}, महारत {percent}', '{name}, தேர்ச்சி {percent}'],
  'teaching': ['सिखा रहे हैं', 'கற்பிக்கிறீர்கள்'],
  'difficulty {level}': ['कठिनाई {level}', 'கடினம் {level}'],
  'Your mastery': ['आपकी महारत', 'உங்கள் தேர்ச்சி'],
  '(mastered)': ['(महारत हासिल)', '(தேர்ச்சி பெற்றது)'],
  'Readiness': ['तैयारी', 'தயார்நிலை'],
  '(your weakest prerequisite)': ['(आपकी सबसे कमज़ोर पूर्वापेक्षा)', '(உங்கள் பலவீனமான முன்தேவை)'],
  'Placement quiz': ['प्लेसमेंट क्विज़', 'நிலையறி வினாடி வினா'],
  'Practice': ['अभ्यास', 'பயிற்சி'],
  'Prerequisites not mastered yet': ['जिन पूर्वापेक्षाओं में महारत बाकी है', 'இன்னும் தேர்ச்சி பெறாத முன்தேவைகள்'],
  "None. You're ready for this skill.": ['कोई नहीं। आप इस कौशल के लिए तैयार हैं।', 'ஏதுமில்லை. இந்தத் திறனுக்கு நீங்கள் தயார்.'],
  'Learning path': ['सीखने का क्रम', 'கற்றல் பாதை'],
  "Nothing left: you've mastered it.": ['कुछ बाकी नहीं: आप इसमें महारत पा चुके हैं।', 'எதுவும் மீதமில்லை: இதில் தேர்ச்சி பெற்றுவிட்டீர்கள்.'],
  'Select a skill.': ['कोई कौशल चुनें।', 'ஒரு திறனைத் தேர்ந்தெடுக்கவும்.'],

  // sessions
  'Your learning sessions': ['आपके सीखने के सत्र', 'உங்கள் கற்றல் அமர்வுகள்'],
  'Take the pre-quiz before a session starts and the post-quiz after it ends. Credits move only when both are done.': [
    'सत्र शुरू होने से पहले प्री-क्विज़ और खत्म होने के बाद पोस्ट-क्विज़ दें। दोनों पूरे होने पर ही क्रेडिट स्थानांतरित होते हैं।',
    'அமர்வு தொடங்கும் முன் முன்-வினாடி வினாவையும், முடிந்த பின் பின்-வினாடி வினாவையும் எழுதுங்கள். இரண்டும் முடிந்தால் மட்டுமே கிரெடிட்கள் மாற்றப்படும்.',
  ],
  'No sessions yet.': ['अभी कोई सत्र नहीं है।', 'இன்னும் அமர்வுகள் இல்லை.'],
  '{hours} h': ['{hours} घंटे', '{hours} மணி'],
  'Your teaching scores': ['आपके शिक्षण स्कोर', 'உங்கள் கற்பித்தல் மதிப்பெண்கள்'],
  'The average rise from pre-quiz to post-quiz score in your sessions.': [
    'आपके सत्रों में प्री-क्विज़ से पोस्ट-क्विज़ स्कोर में औसत बढ़त।',
    'உங்கள் அமர்வுகளில் முன்-வினாடி வினாவிலிருந்து பின்-வினாடி வினாவுக்கு மதிப்பெண்ணின் சராசரி உயர்வு.',
  ],
  '{gain} points over {count} sessions': ['{count} सत्रों में {gain} अंक', '{count} அமர்வுகளில் {gain} புள்ளிகள்'],
  'Not scored yet: {count} of {needed} sessions': [
    'अभी स्कोर नहीं: {needed} में से {count} सत्र',
    'இன்னும் மதிப்பெண் இல்லை: {needed} அமர்வுகளில் {count}',
  ],
  'Pre-quiz': ['प्री-क्विज़', 'முன்-வினாடி வினா'],
  'Post-quiz': ['पोस्ट-क्विज़', 'பின்-வினாடி வினா'],

  // matches
  'Matches': ['मिलान', 'பொருத்தங்கள்'],
  'Add a skill you want to learn to see matches.': [
    'मिलान देखने के लिए वह कौशल जोड़ें जो आप सीखना चाहते हैं।',
    'பொருத்தங்களைக் காண நீங்கள் கற்க விரும்பும் திறனைச் சேர்க்கவும்.',
  ],
  'No matching teacher yet.': ['अभी कोई उपयुक्त शिक्षक नहीं है।', 'இன்னும் பொருத்தமான ஆசிரியர் இல்லை.'],
  'match {score}/100': ['मिलान {score}/100', 'பொருத்தம் {score}/100'],
  'a step ahead of you': ['आपसे एक कदम आगे', 'உங்களை விட ஒரு படி முன்னால்'],
  'turns up to sessions': ['सत्रों में उपस्थित रहते हैं', 'அமர்வுகளுக்குத் தவறாமல் வருகிறார்'],
  'free when you are': ['आपके खाली समय में उपलब्ध', 'நீங்கள் ஓய்வாக இருக்கும்போது கிடைக்கிறார்'],
  'reaches your target level': ['आपके लक्ष्य स्तर तक पहुँचे हुए', 'உங்கள் இலக்கு நிலையை எட்டியவர்'],
  'Mutual: they want to learn {skills} from you': [
    'आपसी: वे आपसे {skills} सीखना चाहते हैं',
    'பரஸ்பரம்: அவர் உங்களிடமிருந்து {skills} கற்க விரும்புகிறார்',
  ],
  'Mutual: they can teach you {skills}': [
    'आपसी: वे आपको {skills} सिखा सकते हैं',
    'பரஸ்பரம்: அவர் உங்களுக்கு {skills} கற்பிக்க முடியும்',
  ],
  'Swap: no credits while neither of you is more than {hours} hours ahead': [
    'अदला-बदली: जब तक कोई भी {hours} घंटे से ज़्यादा आगे न हो, कोई क्रेडिट नहीं लगता',
    'பரிமாற்றம்: இருவரில் யாரும் {hours} மணி நேரத்துக்கு மேல் முன்னிலையில் இல்லாத வரை கிரெடிட் தேவையில்லை',
  ],
  'Accepting makes this a swap: no credits while neither of you is more than {hours} hours ahead': [
    'स्वीकार करने पर यह अदला-बदली बन जाएगी: जब तक कोई भी {hours} घंटे से ज़्यादा आगे न हो, कोई क्रेडिट नहीं',
    'ஏற்றால் இது பரிமாற்றமாகும்: இருவரில் யாரும் {hours} மணி நேரத்துக்கு மேல் முன்னிலையில் இல்லாத வரை கிரெடிட் தேவையில்லை',
  ],
  'Swaps': ['अदला-बदली', 'பரிமாற்றங்கள்'],
  'Proposed: everyone must accept by {time}': [
    'प्रस्तावित: सभी को {time} तक स्वीकार करना होगा',
    'முன்மொழிவு: அனைவரும் {time} க்குள் ஏற்க வேண்டும்',
  ],
  'Active: no credits while nobody is more than {hours} hours ahead of what they have taught': [
    'चालू: जब तक कोई भी अपने सिखाए घंटों से {hours} घंटे से ज़्यादा आगे न हो, कोई क्रेडिट नहीं लगता',
    'செயலில்: யாரும் தாம் கற்பித்ததை விட {hours} மணி நேரத்துக்கு மேல் முன்னிலையில் இல்லாத வரை கிரெடிட் தேவையில்லை',
  ],
  'You teach {name} {skill}': ['आप {name} को {skill} सिखाते हैं', 'நீங்கள் {name} அவர்களுக்கு {skill} கற்பிக்கிறீர்கள்'],
  '{name} teaches you {skill}': ['{name} आपको {skill} सिखाते हैं', '{name} உங்களுக்கு {skill} கற்பிக்கிறார்'],
  '{name} teaches {learner} {skill}': [
    '{name} {learner} को {skill} सिखाते हैं',
    '{name} {learner} அவர்களுக்கு {skill} கற்பிக்கிறார்',
  ],
  'free together: {times}': ['दोनों खाली: {times}', 'இருவரும் ஓய்வு: {times}'],
  'Leave': ['छोड़ें', 'விலகு'],
  'this swap has ended': ['यह अदला-बदली समाप्त हो चुकी है', 'இந்தப் பரிமாற்றம் முடிந்துவிட்டது'],
  'their learners improve': ['उनके शिक्षार्थी बेहतर होते हैं', 'இவரிடம் கற்பவர்கள் முன்னேறுகிறார்கள்'],
  'Send request': ['अनुरोध भेजें', 'கோரிக்கை அனுப்பு'],
  'Requests': ['अनुरोध', 'கோரிக்கைகள்'],
  '{name} wants to learn {skill} from you': [
    '{name} आपसे {skill} सीखना चाहते हैं',
    '{name} உங்களிடமிருந்து {skill} கற்க விரும்புகிறார்',
  ],
  'You asked {name} to teach you {skill}': [
    'आपने {name} से {skill} सिखाने को कहा',
    '{skill} கற்பிக்குமாறு {name} அவர்களிடம் கேட்டீர்கள்',
  ],
  'Waiting for a reply': ['जवाब की प्रतीक्षा', 'பதிலுக்காகக் காத்திருக்கிறது'],
  'Accepted': ['स्वीकार किया गया', 'ஏற்கப்பட்டது'],
  'Declined': ['अस्वीकार किया गया', 'மறுக்கப்பட்டது'],
  'Cancelled': ['रद्द किया गया', 'ரத்து செய்யப்பட்டது'],
  'Accept': ['स्वीकार करें', 'ஏற்றுக்கொள்'],
  'Decline': ['मना करें', 'மறு'],
  'Cancel': ['रद्द करें', 'ரத்து செய்'],
  'this is no longer a match': ['अब यह मिलान उपयुक्त नहीं रहा', 'இது இனி பொருத்தமாக இல்லை'],
  'you already have an open request with this teacher': [
    'इस शिक्षक के साथ आपका एक अनुरोध पहले से खुला है',
    'இந்த ஆசிரியரிடம் ஏற்கனவே ஒரு கோரிக்கை நிலுவையில் உள்ளது',
  ],

  // quiz
  'Practice quiz': ['अभ्यास क्विज़', 'பயிற்சி வினாடி வினா'],
  'Pre-session quiz': ['सत्र-पूर्व क्विज़', 'அமர்வுக்கு முந்தைய வினாடி வினா'],
  'Post-session quiz': ['सत्र-पश्चात क्विज़', 'அமர்வுக்குப் பிந்தைய வினாடி வினா'],
  'Back to sessions': ['सत्रों पर वापस', 'அமர்வுகளுக்குத் திரும்பு'],
  'Back to skill tree': ['कौशल वृक्ष पर वापस', 'திறன் மரத்துக்குத் திரும்பு'],
  'Question {number} of {total}': ['प्रश्न {number} / {total}', 'கேள்வி {number} / {total}'],
  '✓ correct answer': ['✓ सही उत्तर', '✓ சரியான பதில்'],
  'Right.': ['सही।', 'சரி.'],
  'Not quite.': ['सही नहीं।', 'சரியல்ல.'],
  'You got {score} of {total}.': ['आपके {total} में से {score} सही हैं।', '{total}-இல் {score} சரி.'],
  'Your mastery is {percent}.': ['आपकी महारत {percent} है।', 'உங்கள் தேர்ச்சி {percent}.'],
  'Submit answers': ['उत्तर जमा करें', 'பதில்களைச் சமர்ப்பி'],

  // question review (admin)
  'Question review': ['प्रश्न समीक्षा', 'கேள்வி மதிப்பாய்வு'],
  'Question': ['प्रश्न', 'கேள்வி'],
  'Option {number}': ['विकल्प {number}', 'விருப்பம் {number}'],
  'Option {number} is correct': ['विकल्प {number} सही है', 'விருப்பம் {number} சரியானது'],
  'Explanation': ['व्याख्या', 'விளக்கம்'],
  'Difficulty': ['कठिनाई', 'கடினம்'],
  'easy': ['आसान', 'எளிது'],
  'medium': ['मध्यम', 'நடுத்தரம்'],
  'hard': ['कठिन', 'கடினமானது'],
  'pending': ['लंबित', 'நிலுவையில்'],
  'approved': ['स्वीकृत', 'ஏற்கப்பட்டது'],
  'rejected': ['अस्वीकृत', 'நிராகரிக்கப்பட்டது'],
  'Approve': ['स्वीकार करें', 'ஏற்றுக்கொள்'],
  'Save': ['सहेजें', 'சேமி'],
  'Reject': ['अस्वीकार करें', 'நிராகரி'],
  'Skill to generate for': ['किस कौशल के लिए बनाएँ', 'எந்தத் திறனுக்கு உருவாக்க'],
  'Difficulty to generate': ['बनाने की कठिनाई', 'உருவாக்க வேண்டிய கடினம்'],
  'How many': ['कितने', 'எத்தனை'],
  'Generating…': ['बनाए जा रहे हैं…', 'உருவாக்கப்படுகிறது…'],
  'Generate drafts': ['मसौदे बनाएँ', 'வரைவுகளை உருவாக்கு'],
  'Show status': ['स्थिति दिखाएँ', 'நிலையைக் காட்டு'],
  'Show skill': ['कौशल दिखाएँ', 'திறனைக் காட்டு'],
  'All skills': ['सभी कौशल', 'அனைத்துத் திறன்கள்'],
  'No questions with this status.': ['इस स्थिति वाले कोई प्रश्न नहीं।', 'இந்த நிலையில் கேள்விகள் இல்லை.'],
}

const COLUMN = { hindi: 0, tamil: 1 }

export const LangContext = createContext('english')

/** t('Option {number}', { number: 2 }) in the chosen language. */
export function useT() {
  const lang = useContext(LangContext)
  return (text, values = {}) =>
    (STRINGS[text]?.[COLUMN[lang]] ?? text).replace(/\{(\w+)\}/g, (_, key) => values[key])
}
