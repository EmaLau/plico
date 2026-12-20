# Design

How Plico's web page looks and why. The colours come from one shared palette, used by Plico and its sister project
[Universal Converter](https://github.com/EmaLau/universal-converter): the two pages look alike and differ only in
their accent colour.

1. **Paper base, one red accent.** The background is a warm paper white (`#fffdf7`, `#121212` in dark mode). Plico's
   red (`#d32b26`) is kept for the main action, the app icon, the language switch and links. Destructive tools
   (Delete pages, Redact) are not red because of this: they are recognised by their name and icon.
2. **Tools in coloured blocks.** The home page shows every tool at once, as pills inside one block per category:
   Organize sand, Convert blue, Edit lilac, Security green, Advanced yellow. The most used tools come first in each
   block; links to other apps come last and carry an ↗. Coral is left out of the blocks because it sits too close to
   the red accent.
3. **File types keep their colours.** A PDF is coral, a document blue, an image lilac, in the file list and in the
   small format labels of the conversion tools, the same as in the Converter.
4. **Colour never carries a state alone.** Selected pages have a dark border and a check mark; pages to delete have a
   red border, a bin icon and faded content. Selection is dark ink, not red, so it can't be mistaken for deletion.
   Errors have an icon and a sentence.
5. **Light, dark and more contrast** follow the system (`light-dark()`, `prefers-contrast: more`). Text on the
   coloured blocks is near black in light mode and near white in dark mode, at least 4.5:1.
6. **The tool screens are editors**, so they keep their layout: only the colours follow these rules. The upload box
   has the text on the left and the button on the right; the action bar at the bottom stays.
