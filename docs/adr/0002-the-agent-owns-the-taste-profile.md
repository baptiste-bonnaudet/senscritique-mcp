# The agent owns the taste profile, not the server

A Taste Profile costs minutes of rate-limited fetching, so it has to outlive
the process that computed it, and the obvious home would be a file the server
writes. We are not doing that: the server computes a profile and hands it back,
and the agent writes it to `~/.senscritique/taste/<username>.<universe>.json`.
ADR 0001 therefore still holds, the server keeps no disk state and needs no
write access anywhere, and the profile stays something its subject can read,
edit by hand and put under version control. The cost is that a client which
never saves the payload will pay for the build again, which is a trade we make
knowingly.
