from typing import Final

# More than the publisher needs to give up on a new connection to a broker that does not answer,
# about 4 seconds. If the broker stops answering on a pooled connection, it needs about 6: the
# thread then goes on for a moment after this timeout, and its task may still be sent.
ENQUEUE_TIMEOUT_SECONDS: Final = 5
