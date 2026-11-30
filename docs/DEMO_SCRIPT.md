# Demo script (about 7 minutes)

Record the screen at https://edxso-commenter-discovery.vercel.app with the browser at 100% zoom.

1. **Problem and constraint (0:00-0:45).** "EDXSO wants people in the school ecosystem. LinkedIn has no public API
   for post search or comments, so this tool uses a licensed provider, HarvestAPI through Firecrawl. It never logs
   in to LinkedIn." Open the "How ranking works" panel at the bottom for a second.
2. **Phrase input (0:45-1:15).** Show "K12 B2B Sales" and the three data sources. Say the public deployment runs
   the recorded live capture from 30 Nov, and that live and supplied-URL modes need the provider key.
3. **Run (1:15-2:00).** Click Run pipeline. Point at the six stage boxes turning green with timings.
4. **Post discovery (2:00-3:00).** The five post cards: author, date, comment count, snippet, link. Open one post in
   a new tab to show it is real. Explain the rule: newest five that have at least one comment.
5. **Commenter extraction (3:00-4:00).** The stats line: 22 comments and replies, 15 unique people, LinkedIn counts
   27. Point to Melissa C. with two comments counted once, and to the "Commented on" column linking back to posts.
6. **AI analysis and ranking (4:00-5:45).** Walk the top two and the bottom two. Hover a score to show LLM,
   embedding and engagement parts. Read one explanation aloud. Mention the "Managing Principal" homonym the rubric
   handles.
7. **Export (5:45-6:30).** Download CSV and JSON; open the CSV and show `post_urls` and the tagged comments.
8. **CLI and repo (6:30-7:00).** In a terminal: `python -m discovery "K12 B2B Sales"`. Show README limitations and
   the compliant path to production.
