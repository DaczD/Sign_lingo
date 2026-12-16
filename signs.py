"""
signs.py - Sign data: the sign list, how-to descriptions, coaching tips and look-alike pairs.
Add or edit a sign here (and its detection rule in detection.py).
"""

# ====================== SIGN DESCRIPTIONS ======================
SIGN_GUIDE = {
    "A": "Fist with thumb resting on the side of the index finger.",
    "B": "Flat hand, fingers together pointing up, thumb across palm.",
    "C": "Curve your hand into a C shape (like holding a cup).",
    "D": "Index finger up, other fingers and thumb form a circle.",
    "E": "All fingertips touching the thumb (curled).",
    "F": "Index + thumb make a circle, other three fingers up.",
    "G": "Index finger and thumb pointing sideways, other fingers closed.",
    "H": "Index and middle finger together pointing sideways.",
    "I": "Only pinky finger up.",
    "J": "Pinky up, then draw a J in the air.",
    "K": "Index + middle in V, thumb between them.",
    "L": "Index up + thumb out (L shape).",
    "M": "Three fingers folded over the thumb.",
    "N": "Two fingers folded over the thumb.",
    "O": "All fingers and thumb form a full circle.",
    "P": "Like K but pointing downward.",
    "Q": "Like G but pointing downward.",
    "R": "Index and middle finger crossed.",
    "S": "Fist with thumb wrapped over the fingers.",
    "T": "Fist with thumb between index and middle finger.",
    "U": "Index and middle finger together pointing up.",
    "V": "Index and middle finger in a clear V.",
    "W": "Index, middle and ring fingers up.",
    "X": "Index finger bent into a hook.",
    "Y": "Thumb and pinky out (phone shape).",
    "Z": "Index finger draws a Z in the air.",
    "I LOVE YOU": "Thumb, index finger and pinky stick out; fold the middle and ring fingers down.",
    "THUMBS UP": "Make a fist and point the thumb straight up.",
    "THUMBS DOWN": "Make a fist and point the thumb straight down.",
    "THREE": "Thumb, index and middle fingers stretched out; ring and pinky folded.",
    "FOUR": "Four fingers up and spread apart, thumb folded across the palm.",
    "FIVE": "Open hand with all five fingers spread wide.",
    "SEVEN": "Index, middle and pinky up; touch your thumb to the ring finger.",
    "EIGHT": "Index, ring and pinky up; touch your thumb to the middle finger.",
}

ALPHABET = list("ABCDEFGHIJKLMNOPQRSTUVWXYZ") + [
    "I LOVE YOU", "THUMBS UP", "THUMBS DOWN", "THREE", "FOUR", "FIVE", "SEVEN", "EIGHT",
]   # after Z: static signs (hand shape only, no motion)


def _spoken_name(sign):
    return f"the letter {sign}" if len(sign) == 1 else f"the sign for {sign.lower()}"


def _short_name(sign):
    return sign if len(sign) == 1 else sign.lower()


def _list_names(signs):
    names = [_short_name(s) for s in signs]
    if len(names) <= 1:
        return "".join(names)
    return ", ".join(names[:-1]) + " and " + names[-1]


# Extra coaching beyond SIGN_GUIDE: the usual mistakes for each letter.
LETTER_TIPS = {
    "A": "Keep your thumb beside your fist, not folded across the fingers - that would be an S.",
    "B": "Squeeze your fingers together and tuck the thumb across your palm.",
    "C": "Leave a gap between your thumb and fingers. Closing it would make an O.",
    "D": "Only the index finger points up; the other fingers curl to touch your thumb.",
    "E": "Bend all your fingers down and tuck the thumb underneath. No finger should stick out.",
    "F": "Make the circle with your thumb and index finger, and keep the other three fingers straight.",
    "G": "Turn your hand sideways so the index finger and thumb both point to the side.",
    "H": "It's like G, but with two fingers: index and middle together, pointing sideways.",
    "I": "Only the pinky is up. Tuck your thumb across the other fingers.",
    "J": "Hold an I first, then trace a J downward and curve it to the side.",
    "K": "Spread the index and middle fingers and press your thumb against the base of the middle finger.",
    "L": "Fold the other three fingers away and make a clear right angle with thumb and index.",
    "M": "Three fingers go over your thumb, so the thumb hides underneath.",
    "N": "Two fingers go over your thumb. One finger fewer than M.",
    "O": "Round your fingers until they meet the thumb, leaving a hole in the middle.",
    "P": "Make a K, then tilt your wrist so the fingers point down.",
    "Q": "Make a G, then tilt your wrist so it points down.",
    "R": "Cross your middle finger over your index finger, like crossing your fingers for luck.",
    "S": "Wrap your thumb across the front of the curled fingers, don't tuck it between them.",
    "T": "Poke the thumb up between the index and middle fingers.",
    "U": "Keep the two fingers pressed together. Spreading them makes a V.",
    "V": "Spread the two fingers apart. Keeping them together makes a U.",
    "W": "Spread three fingers and hold the pinky down with your thumb.",
    "X": "Bend the index finger into a hook. Don't straighten it.",
    "Y": "Stretch the thumb and pinky wide apart and curl the other three fingers.",
    "Z": "Keep your index finger pointing out and trace a big Z in the air.",
    "I LOVE YOU": "It is a Y with the index finger added - keep the middle and ring fingers folded.",
    "THUMBS UP": "Keep the four fingers tightly curled so the thumb is the highest point.",
    "THUMBS DOWN": "Turn your fist over - the thumb should be the lowest point.",
    "THREE": "Fold the ring and pinky down and spread the thumb, index and middle apart.",
    "FOUR": "Spread the fingers and fold the thumb over your palm.",
    "FIVE": "Stretch every finger, including the thumb, as wide as you can.",
    "SEVEN": "Bend only the ring finger down to meet your thumb.",
    "EIGHT": "Bend only the middle finger down to meet your thumb.",
}

# Look-alike pairs and the one thing that tells them apart.
DIFFS = {frozenset(pair): text for pair, text in [
    (("U", "V"), "U keeps the two fingers together, V spreads them apart."),
    (("M", "N"), "M has three fingers over the thumb, N has two."),
    (("A", "S"), "In A the thumb stays at the side, in S it wraps across the front of the fingers."),
    (("R", "U"), "R crosses the middle finger over the index finger, U keeps them side by side."),
    (("K", "P"), "K points up, and P is the same shape pointing down."),
    (("G", "Q"), "G points sideways, and Q is the same shape pointing down."),
    (("G", "H"), "G uses the index finger and thumb, H uses the index and middle fingers."),
    (("I", "J"), "J starts as an I, then you draw a J in the air."),
    (("E", "S"), "E curls the fingertips down to the thumb, S makes a tight fist with the thumb across the front."),
    (("T", "N"), "T tucks the thumb between the index and middle fingers, N puts it under two fingers."),
    (("C", "O"), "C leaves a gap, O closes into a round circle."),
    (("V", "W"), "W adds the ring finger to the V."),
    (("X", "D"), "X hooks the index finger, D keeps it straight up."),
    (("I LOVE YOU", "Y"), "I LOVE YOU adds the index finger to the Y shape."),
    (("THUMBS UP", "THUMBS DOWN"), "Same fist - the thumb points up for THUMBS UP and down for THUMBS DOWN."),
    (("A", "THUMBS UP"), "A keeps the thumb resting at the side of the fist, THUMBS UP points it straight up."),
    (("FOUR", "FIVE"), "FIVE stretches the thumb out, FOUR folds it across the palm."),
    (("B", "FOUR"), "B keeps the fingers together, FOUR spreads them apart."),
    (("SEVEN", "EIGHT"), "SEVEN touches the thumb to the ring finger, EIGHT to the middle finger."),
    (("EIGHT", "F"), "F touches the thumb to the index finger, EIGHT to the middle finger."),
    (("THREE", "W"), "THREE uses thumb, index and middle, W uses index, middle and ring."),
    (("D", "L"), "L has the thumb stretched out, D keeps the thumb touching the other fingers."),
]}
LOOKALIKE = {}
for _pair in DIFFS:
    _a, _b = sorted(_pair)
    LOOKALIKE.setdefault(_a, _b)
    LOOKALIKE.setdefault(_b, _a)
 