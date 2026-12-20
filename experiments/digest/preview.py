"""Save the experimental digest as an [Example] Buttondown draft and email a test copy to PREVIEW_TO only.

Never sends to subscribers (mode "draft"), never touches state. The edition key ends in -digest-example, so it can't
collide with the week's real edition.
usage: python experiments/digest/preview.py TOPIC WEEK_MONDAY DIGEST_MD       needs BUTTONDOWN_API_KEY and PREVIEW_TO
"""
import os
import re
import sys

sys.path.insert(0, "src")
from congress_ai import topics  # noqa: E402
from topic_mail import send  # noqa: E402


def main(topic: str, week: str, md_path: str) -> None:
    to = os.environ.get("PREVIEW_TO", "").strip()
    if not to or not os.environ.get("BUTTONDOWN_API_KEY"):
        sys.exit("PREVIEW_TO and BUTTONDOWN_API_KEY are both required; nothing sent")
    md = open(md_path).read()
    title = re.match(r"# (.+)", md).group(1)
    body = md.split("\n", 1)[1].lstrip()
    t = topics.use(topic)
    r = send(t.TAG, f"{topics.TEXT['example_prefix']}{title}"[:250], body, edition=f"{t.SLUG}-{week}-digest-example",
             mode="draft", preview_to=[to])
    print({x: r.get(x) for x in ("action", "id", "status")})


if __name__ == "__main__":
    main(*sys.argv[1:4])
