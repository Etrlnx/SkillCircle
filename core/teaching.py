"""Teaching effectiveness (M6, docs/RULES.md "Teaching effectiveness"): learning gain and teacher score."""

MIN_SESSIONS = 3       # fewer quizzed sessions than this say too little to show a score
DEFAULT_SCORE = 0.5    # the score until then


def learning_gain(pre, post):
    """Post-quiz score minus pre-quiz score (-1 to 1), from each quiz's list of right / wrong answers."""
    return sum(post) / len(post) - sum(pre) / len(pre)


def teaching_score(gains):
    """A teacher's score in one topic: the average gain over their sessions in it."""
    if len(gains) < MIN_SESSIONS:
        return DEFAULT_SCORE
    return sum(gains) / len(gains)
