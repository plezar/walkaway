# Deliver Wake-ups through Codex’s shared local daemon

A conversation can keep its writer lock while its terminal sits idle. Walkaway uses the daemon that hosts ordinary Codex sessions so it can deliver a Wake-up to the submitting conversation whether its terminal is open or closed. Walkaway checks thread access before submitting to CRC because a separate app server can read a saved conversation while another process still holds its writer lock.
