This is a classic problem when bridging two completely different file formats (a Kindle Mobi7 binary offset vs. a PDF-extracted HTML DOM). Since the HTML comes from a PDF
  extraction tool (like Google Cloud Document AI, given the datalab-output structure) and the annotations come from Amazon Whispersync, the start and end offsets in the JSON are
  completely useless for direct index insertion into the HTML.

  Furthermore, because the HTML is OCR/PDF-extracted, there will be hyphenation differences, missing spaces, and slight typos compared to the pure Kindle context text.

  Here is my proposed plan to safely and accurately correlate and inject these annotations without breaking the HTML structure. As requested, I am only outlining the plan for your
  review and will not implement it yet.

  The Plan: Sequential Fuzzy Matching & DOM Mapping

  1. Create a Global Text-to-DOM Map
  Trying to find and wrap text across arbitrary HTML tags using regex on the raw HTML file is extremely brittle. Instead, we will:
   * Parse the HTML into a DOM tree (using BeautifulSoup).
   * Traverse the tree in order and extract all visible text nodes (NavigableString).
   * Build a continuous, normalized string of the entire book (lowercased, stripping punctuation, and squashing multiple spaces into single spaces).
   * Simultaneously build an Index Map: a data structure that maps every character index in this continuous string back to its original TextNode and local offset within that node.

  2. Sequential Fuzzy Search
  Because the Kindle annotations provide a context string (the exact text highlighted), we will use this to find the highlight in our continuous string.
   * We will sort the annotations by their Kindle start position. Because Kindle positions are strictly chronological, we know Annotation #2 must appear after Annotation #1.
   * We will normalize the context string using the exact same rules (lowercase, squash spaces, remove punctuation).
   * We will slide a search window forward through our continuous HTML string. Because of OCR errors, we will use a fuzzy string matching algorithm (like Python's regex module with
     substitution tolerances, or thefuzz library) to find the best match for the context.
   * Once matched, we get the start and end indices in the continuous string.

  3. Note & Highlight Correlation
  As we saw in the exploratory script, 109 out of 130 notes share an exact start position with a highlight.
   * We will merge these into single "Annotated Highlight" objects.
   * For the 21 "orphan" notes (where context might be null), we will interpolate their target location in the HTML by looking at the successfully mapped highlights immediately
     before and after them in the Kindle offsets.

  4. Safe Cross-Node DOM Wrapping
  A highlight might start in the middle of an <i> tag and end three paragraphs later.
   * Using our Index Map, we will translate the continuous string start and end indices back into a list of affected TextNodes.
   * We will precisely split the first and last TextNodes at the boundary offsets.
   * For Highlights: We will replace the targeted text nodes with copies wrapped in <span class="highlight highlight-{color}">.
   * For Notes: HTML5 <details> and <summary> are technically block elements and can cause formatting breaks if inserted naively across paragraph tags. To solve this:
       * We will wrap the target text in <summary style="display:inline">.
       * We will wrap the whole unit in <details class="kindle-note" style="display:inline">.
       * The note content will be placed in a <span class="note-content"> inside the details block.
       * If a note spans across multiple block elements (like across two <p> tags), we will wrap the segments individually or inject the <details> wrapper around their nearest
         common ancestor to prevent invalid HTML.

  5. Injecting CSS
  Finally, we will create a <style> block and prepend it to the HTML <head> containing:
   * Classes for the colors defined in the JSON (.highlight-yellow, .highlight-orange, .highlight-pink, .highlight-blue).
   * Styling for the <details>/<summary> note wrappers (e.g., a cursor change, an underline, or a small pop-over effect for the note content).

  ---

  Does this sound like a solid approach to you? If you approve, I will write the Python script to execute this plan.