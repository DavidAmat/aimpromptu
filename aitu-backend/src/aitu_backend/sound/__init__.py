"""The piano sound of a printed score.

The notes that the OCR reads from a score are turned into a MIDI performance for a sampled piano:
how loud each note is, when the sustain pedal is lifted (at every bar line), and which switches of
the sample set are on. This package holds the sound setting (what the user can change), the
pedal and loudness rules, and the MIDI writer.
"""
