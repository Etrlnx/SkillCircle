# Plan for the initial review feedback

Source: `fixes.txt`. Numbers like (L12) are line numbers in that file.

The order: first what needs no answer from the reviewer, then what does. Payments come after teacher
accounts, because only a verified teacher can charge. The UI rework comes last, so new screens are
designed once. If the next review is close, start M19 earlier.

## Stage 1: can start now

### M12. Harder test to qualify as a teacher (L12)
- Today a random guesser reaches "mastered" 9.3% of the time on the 10-question placement quiz.
- Add a separate teaching test. Proposed rule: 10 questions, mostly medium and hard, at least 8 correct
  (a guesser passes about 0.04% of the time).
- The new questions must be more complex than today's: applied, multi-step problems rather than recall.
- Needs many more questions. There are 10 per skill (2 hard) and a retake only uses unseen ones, so
  aim for at least 30 per skill, reviewed before use.
- Decide: do people already listed as teachers have to take it again?
- Done when: listing a skill to teach requires passing the new test.

### M13. Fix what happens when a teacher drops a student (not in fixes.txt)
- Cancelling an accepted request leaves booked sessions on the calendar: cancel them too.
- Leaving a swap or three-person cycle notifies nobody: notify the others.
- Decide: should late cancellations count against a teacher's reliability?
- Must be done before anyone pays for a session (M18).

### M14. Teacher ratings in matching (L18)
- Show each teacher's average rating and number of ratings, once they have at least 3.
- Include it in the match score, and rerun `synthetic/evaluate_matching.py` to compare.

### M15. Two-hour time slots (L10)
- Eight slots from 06:00 to 22:00. Morning (06–12), Afternoon (12–18) and Evening (18–22) buttons
  select a whole group. Evening now starts at 18:00 instead of 17:00.
- Touches availability, booking, matching overlap, swap proposals, demo data and the synthetic generator.
- Existing databases need converting, as the slot column only accepts three values.

### M16. Choose the model: local Qwen or Gemini (L32)
- A setting picks the provider. The Gemini API key comes from an environment variable, never the repo.
- With Gemini, skill names and study plan details leave the machine; update the docs that say otherwise.
- Done when: question generation and study plans work with either.

### M21. Help tickets (not in fixes.txt)
- Extend the existing reports (`backend/safety.py`); no separate ticket system.
- A student or a teacher opens a ticket about the other, optionally linked to a session.
- An admin must write a reply to resolve it. Today there is only "Mark resolved".
- A "My tickets" list shows the sender each ticket's status and reply.
- The admin sees the oldest open tickets first. Proposed target: answer within 2 days.
- With payments (M18): opening a ticket does not lift the booking block. It stays until the admin marks
  the session charged or waived.
- Done when: a user can open a ticket and read the admin's reply.

### M22. Three strikes for repeating a topic (not in fixes.txt)
- Stops a student using up tutors' time on a topic without making progress. Counted per student and
  topic, across all tutors.
- No strikes until the student has used the topic's expected hours, so the limit scales with the topic
  (about 7 hours for Git, 17 for Deep Learning).
- After that, each session that raises mastery by less than 0.1 (proposed) is a strike. A missing
  post-quiz or a student no-show counts too. Cancelled sessions and tutor no-shows do not.
- The student is warned at each strike. The third blocks the topic for good. The app applies this from
  the quiz results, and tutors get no more requests for it from that student.
- The tutor sees their learner's pre- and post-quiz scores and can recommend an earlier block with a
  reason. An admin decides, never the tutor alone: a tutor's score depends on how much learners improve.
- The student can appeal with a help ticket (M21).
- Builds on the existing stuck rule. One check in `booking_block` (`backend/sessions.py`) covers
  matching, requests, booking and swaps. The sign-up consent already covers showing quiz results to
  session partners.
- Replaces the current promise in `README.md` that a stuck student is not banned.
- Needs: M21.
- Done when: after the third strike the topic cannot be requested or booked.

### Also now: drop LightGBM and LambdaRank (L29)
It was never built, so this is only removing it from `README.md`.

## Stage 2: needs the reviewer's answers

### M17. Teacher accounts and college verification (L2–L5, L13, L31)
- A teacher record holding details, qualification, verification status, progress and ratings.
- Teacher-only options and screens.
- Teachers can also learn, but are matched only with teachers.
- Sign in with Google: any Gmail account works, a college one is preferred.
- College verification: the user uploads their college ID card and an admin approves it. No OCR. The
  image is then deleted; only the ID number is kept, so one card cannot verify two accounts.
- Needs: questions 1–3 and 8. Also a Google OAuth client ID, which you have to create.

### M18. Pricing and payments (L23–L26)
- Learning from a student is free; learning from a teacher is paid, priced by qualification.
- Price management: an admin sets the rate for each qualification level and sees past rate changes,
  payments and refunds. Commission and teacher payouts belong here too, if question 7 calls for them.
- Credit cards, debit cards and UPI through a hosted checkout such as Razorpay, so card details never
  reach our server.
- A record of payments and refunds, separate from the existing credits.
- Pay after the session (proposed, confirm with question 6): the price is locked at booking and falls due
  when the session ends. A teacher who leaves takes no money from the student.
  - One open paid session per student: no new paid booking while one is upcoming or unpaid. This is one
    more check in `booking_block` (`backend/sessions.py`).
  - Booking a paid session needs a verified college ID (M17). The debt is tied to that ID number, so
    signing up again does not clear it.
  - Payment goes through the app, so it knows the session is paid.
  - A session that did not happen is not charged. A teacher no-show costs nothing, and a disagreement
    goes to an admin.
  - Paid sessions do not need the quizzes that credit sessions need before they settle.
  - Accepted risk: a student who never comes back costs a teacher one session. If teachers come from
    outside the college or fees are high, hold the money at booking instead.
  - Open: what happens when one of the two never confirms.
- Needs: M13, M17, M21 and questions 4–7.

### M19. UI rework (L9)
- Richer and more fluid design across every page, keeping English, Hindi and Tamil and working on phones.
- Add more colors so the site is vibrant and less monotone, in both light and dark themes, with text
  still easy to read (not in fixes.txt).
- Needs: question 11.

### Built: dashboard and streak (L14, L19)
- A Dashboard tab shows progress and, for teachers, ratings and sessions taught.
- The streak counts weeks in a row with a confirmed session, taught or learned. It is hidden from
  others unless the user shares it, and then shows next to their name in matches.

### Built: collapsible sidebar (not in fixes.txt)
- The header is now a vertical sidebar on the left for logged-in users, with the tabs listed one below
  another. It shrinks to a strip of icons and expands again, and remembers the choice.
- On phones it starts shrunk, and opens over the page. Visitors still see the top bar.

### M20. Skill subsets and one unified test (L11)
- Split each skill into subtopics. The user ticks the ones they have learned and takes one test
  covering all of them: more ticked subtopics, and deeper ones, mean more questions.
- Largest content job in the plan: subtopics and questions for 35 skills. Builds on M12.
- Needs: question 9.

## Questions for the reviewer

1. Is "teacher" a separate account with its own login, or a verified status added to a student account?
2. Who counts as a teacher: faculty, or any student who passes the harder test?
3. Which qualifications should set the price levels?
4. Do student-to-student sessions keep the current credit system, or become completely free?
5. Does a teacher pay when learning from another teacher?
6. What does "payments received through the app while logging in" mean: a fee at sign-in, a wallet
   top-up, or payment for each session, either at booking or after it (we propose after)?
7. Is a payment gateway in test mode enough? Does the platform keep a commission and pay teachers out?
8. We plan to let anyone sign in with Gmail and have an admin approve their college ID card. Is a
   college Google account enough to skip the card? Do students need verifying, or only teachers?
9. For the unified test, which skills need subtopics, how deep, and who writes and approves the questions?
10. "Leave the skill tree": should it stay as it is, or be removed?
11. Can you share two or three sites or apps whose look you would like us to aim for?
