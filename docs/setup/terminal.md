# Use Broadsheet in a terminal

You need Git and Python 3.10 or later.

1. Clone the repository, and build an issue from the sample digest:

   ```bash
   git clone https://github.com/naheed/broadsheet.git
   cd broadsheet
   python3 skills/broadsheet/scripts/cli.py build \
     --from markdown examples/sample-digest.md \
     --theme editorial --target browser --offline -o broadsheet.html
   ```

2. Open `broadsheet.html` in your browser.

To use a feed, replace the `--from` line with `--from rss` and the feed's address. Without an assistant, Broadsheet doesn't merge articles about the same event or write "Why it matters".

With `--offline`, the page loads nothing from the internet. Without it, the page loads fonts from Google Fonts and a style script from `gstatic.com`.

For the other commands, see the [contributor guide](../../CONTRIBUTING.md#cli-commands).
