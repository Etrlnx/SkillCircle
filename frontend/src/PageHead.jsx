import { useLocation } from 'react-router-dom'
import { useT } from './i18n.js'

// The banner on each signed-in page: what the page is for and three things worth knowing about it.
// Quizzes are left out on purpose, so nothing distracts from an exam.
const PAGES = {
  '/dashboard': ['Your dashboard', 'What you have learned, what you have taught and the credits you can spend.', [
    'Learning from a student costs 1 credit per hour.', 'Teaching earns credits back, and good ratings earn more.', 'Your streak counts weeks in a row with a confirmed session.']],
  '/profile': ['Your profile', 'Tell matching who you are: your languages, your free hours and the skills you offer and want.', [
    'More free hours means more possible matches.', 'To teach a skill, pass its quiz and then its teaching test.', 'People you blocked are listed here too.']],
  '/skills': ['Skill tree', 'Every skill and what it builds on. Pick one to see your mastery and take its quiz.', [
    'At 85% mastery you can take the teaching test.', 'Prerequisites show what to learn first.', 'Your goal and the path to it are highlighted.']],
  '/matches': ['Matches', 'People who fit your level, language and free hours.', [
    'Each match shows why it was picked.', 'A swap is free while neither side runs more than 4 hours ahead.', 'Three people can form a circle when two cannot swap.']],
  '/plan': ['Study plan', 'The steps to your goal in order, each with someone who can teach it.', [
    'Pick a goal to build a plan.', 'Each step is sized by what you still have to learn.', 'The plan names a peer for each step.']],
  '/sessions': ['Sessions', 'Book, meet, take the quizzes and confirm what happened.', [
    'Take the quiz before and after each session.', 'Credits move only when both reports match.', 'Booked hours stay reserved until the session is settled.']],
  '/shop': ['Shop', 'Buy credits, or cash out what you earned as a verified teacher.', [
    'A credit costs more to buy than it pays out.', 'Starter credits can’t pay a teacher account.', 'Cash-outs are approved by an admin.']],
  '/notifications': ['Notifications', 'Requests, bookings, reminders and decisions about your account.', [
    'Unread items are counted in the sidebar.', 'Reminders appear when a session is due.', 'Changes to your swaps and circles are announced here.']],
  '/help': ['Help', 'Raise a ticket about a problem, a question or a bug, and read the reply.', [
    'Safety and money problems are looked at first.', 'A ticket closes with an admin’s reply.', 'Pick the session it is about, so the admin can check it.']],
  '/admin': ['Admin', 'Help tickets, sessions, people, skills, prices and the AI model.', [
    'Answer tickets and resolve disputed sessions.', 'New prices apply to new bookings only.', 'Review questions before students see them.']],
  '/review': ['Question review', 'Approve or reject questions before students see them.', [
    'Check that exactly one option is correct.', 'Only approved questions appear in quizzes.', 'Teaching tests use medium and hard questions.']],
}

export default function PageHead() {
  const t = useT()
  const page = PAGES[useLocation().pathname]
  if (!page) return null
  const [title, text, tips] = page
  return (
    <header className="page-head">
      <p className="eyebrow">SkillCircle</p>
      <h1>{t(title)}</h1>
      <p className="lead">{t(text)}</p>
      <ol>{tips.map((tip) => <li key={tip}>{t(tip)}</li>)}</ol>
    </header>
  )
}
