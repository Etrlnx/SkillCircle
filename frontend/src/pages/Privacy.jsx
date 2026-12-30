import { useT } from '../i18n.js'

// What the site stores, who sees it and what deleting removes. Keep in step with docs/RULES.md "Trust and safety" and
// erase() in backend/accounts.py.
// Shown in English until someone has checked a translation: add it to i18n.js like any other text.
const SECTIONS = [
  ['What we store', [
    'Your name, email address and password. The password is stored scrambled, so nobody can read it.',
    'Your profile: education level, languages, free hours, and the skills you teach and want to learn. For teacher accounts, also the qualification and institution.',
    'Your quiz answers, mastery, study plans and sessions, with their time, place, ratings and comments.',
    'Your credits, purchases and cash-out requests. We never store card or bank details.',
    'Your help tickets, and the people you blocked.',
    'If you verify your college: the college email address or ID number. The photo of an ID card is deleted once an admin decides.',
  ]],
  ['Who sees it', [
    'Other students see your name, a match score with its reasons, and the free hours you share. They see your streak only if you choose to show it.',
    'People matched with a teacher account see its qualification, institution and ratings.',
    'The other person in a session sees its time, place and review. The teacher also sees the learner’s quiz scores for that session.',
    'Admins see names, email addresses, help tickets, cash-outs, ID cards sent for review and sessions that need settling.',
    'We don’t sell your data or show ads.',
  ]],
  ['Other services', [
    'Study plan text and quiz questions are written by an AI model on our own computer, or by Groq or Google Gemini. Those get skill names, goal names and study figures, never your name, email address, ID number or anything you typed.',
    'Your browser loads the site’s fonts from Google, which sees your IP address.',
    'The public site is reached through Cloudflare, and codes are sent through an email provider.',
  ]],
  ['Cookies', [
    'One cookie keeps you logged in, for up to 30 minutes without activity. Your browser also remembers your theme, language and sidebar choice, and the quiz answers you have not submitted yet. There is no tracking.',
  ]],
  ['Deleting your account', [
    'You can delete your account at the bottom of your profile page. Your name, email address, password, profile, skills, mastery, study plans, notifications and own help tickets are removed at once.',
    'Past sessions with their quiz results and star ratings, credit records, cash-outs and reports about other people are kept under the name “Deleted user”, because they are part of other people’s records. Meeting places and your review comments are removed.',
    'If you verified your college, a scrambled fingerprint of that proof is kept, so the free credits can’t be claimed twice.',
    'Backup copies made before you deleted your account may still hold your data.',
  ]],
  ['Suspended accounts and questions', [
    'An admin can suspend an account that breaks the rules. Its data is kept while it is suspended.',
    'To ask about your data or correct it, open a ticket on the Help page.',
  ]],
]

export default function Privacy() {
  const t = useT()
  return (
    <article className="card">
      <h1>{t('Privacy')}</h1>
      <p className="muted">{t('Last updated 30 December 2026')}</p>
      {SECTIONS.map(([title, points]) => (
        <section key={title}>
          <h2>{t(title)}</h2>
          <ul>{points.map((p) => <li key={p}>{t(p)}</li>)}</ul>
        </section>
      ))}
    </article>
  )
}
