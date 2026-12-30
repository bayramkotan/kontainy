"""kontainy — an engine's error, in a sentence that says what to do

Docker answers "driver failed programming external connectivity on endpoint
web (4f…): Bind for 0.0.0.0:8080 failed: port is already allocated". The
person needs "Port 8080 is already in use". The whole text stays one press
away; this is only what is said first.
"""

from __future__ import annotations

import re

_KNOWN = (
    (r"[Bb]ind for \S*?:(\d+) failed|"
     r"listen (?:tcp|udp)\d? \S*?:(\d+): bind: address already in use|"
     r"exposing port \S+ \S*?:(\d+)|"
     r"Failed to bind port (\d+)",
     "Port {0} is already in use. Choose another one."),
    (r"cannot expose privileged port (\d+)",
     "This engine may not use ports below 1024, and {0} is one. "
     "Choose a higher number."),
    (r"[Tt]he container name \"?/?([^\"\s]+)\"? is already in use|"
     r"container name \"([^\"]+)\" is already in use",
     "There is already a container called {0}."),
    (r"toomanyrequests|rate limit",
     "The registry is limiting downloads from this address. Try again "
     "later, or sign in to it."),
    (r"pull access denied|repository does not exist|"
     r"unauthorized|authentication required|requested access to the resource",
     "No such image, or it is private and needs you to sign in. Check the "
     "spelling."),
    (r"manifest (?:for \S+ )?(?:not found|unknown)|not found: manifest",
     "That version of the image does not exist. Check the part after the "
     "colon."),
    (r"no matching manifest for (\S+)",
     "This image has no version for this kind of computer ({0})."),
    (r"no such host|Temporary failure in name resolution|network is "
     r"unreachable|i/o timeout|TLS handshake timeout|Client\.Timeout|"
     r"connection timed out",
     "The registry could not be reached. Check the internet connection."),
    (r"permission denied.*(?:docker\.sock|docker API|daemon socket)",
     "This user may not talk to Docker. Add it to the docker group, then "
     "sign out and in."),
    (r"[Cc]annot connect to the (?:Docker daemon|Podman)|"
     r"failed to connect to the docker API|"
     r"Is the docker daemon running|unable to connect to Podman",
     "The engine is not running. Start it, then try again."),
    (r"no space left on device",
     "The disk is full. Remove unused images or volumes, then try again."),
    (r"[Mm]inimum memory limit",
     "The memory limit is too small. Give it at least 6 MB."),
    (r"executable file not found|no such file or directory: unknown",
     "The image has no such command."),
    (r"command not found$",
     "The engine's program is not installed, or not on the path."),
    (r"[Nn]o such container",
     "That container is gone. The list has been read again."),
    (r"timed out after",
     "It did not answer in time. It may still be working on it."),
)


def last_line(text: str) -> str:
    lines = [part.strip() for part in (text or "").splitlines()
             if part.strip() and not part.strip().startswith(
                 ("Run 'docker", "See 'docker", "See 'podman",
                  "Error: failed to start containers",
                  "failed to start containers"))]
    return lines[-1] if lines else ""


def plain(text: str) -> str:
    """One sentence for this output. Unknown errors keep their own words."""
    for pattern, words in _KNOWN:
        found = re.search(pattern, text or "", re.S)
        if found:
            return words.format(next((g for g in found.groups() if g), ""))
    line = re.sub(r"^(?:docker|podman|Error|error)(?:: |\s+)"
                  r"(?:Error response from daemon: )?", "", last_line(text))
    line = line.replace("Error response from daemon: ", "")
    return line[:1].upper() + line[1:] if line else "It failed without a word."
