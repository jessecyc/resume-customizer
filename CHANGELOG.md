# Changes

## 1.0.2 · 2026-12-23

A stranger followed the README word by word:
- Mac: a double-click on `tailor.command` could not start it. The file was not marked as a program in the repository; now it is, also in
  the ZIP.
- Settings: a folder picked with *Choose…* is saved and looked at at once. It stayed unsaved, above the files of the folder before.
- The commands in the README name the Python that has the packages.

## 1.0.1 · 2026-12-23

**More ordinary résumés, and an honest answer before anything costs money.** Of 21 ordinary one-page résumés that were called
"ready", a page could be made of 5; the others were refused by the program's own checks after the AI had been paid. Now a page can be
made of all 21, and what still cannot be used is said, with the reason, before it costs anything.
- A rehearsal without the AI: for each stored file pages are made in its format and must pass the maker's checks and the proof
  (`engine.rehearsed`, kept in `formats.json` for each state of the folder and each version of the program). Where no format can be
  made, nobody is paid and the reason is said in one sentence with the next step. A format that cannot be made is not followed; its
  lines stay candidates. `engine.storage_state` gives the answer for each file; Settings, the command line and `/api/storage` show it.
- Checks that measured the wrong thing measure the right one, and none became more tolerant:
  dates may stand on the first line of an entry and in more forms (*Jun – Aug 2025*, *Jun 2025 to Aug 2025*, *Summer 2025*,
  *Expected May 2027*); a line ends where its last letter's width ends, not where a slanted 7 leans over; the space behind a slanted f
  is seen; a bullet is drawn so that its ink is that of the stored one, and a ring or a square is no dot; lines drawn with a pen
  count as lines; a phone number has the form of any country and is asked for only where your files have one; an A4 page is compared
  at the exact scale of its picture. A line, a bullet or an underline that none of your files has is refused.
- New formats: section titles in normal letters or in the middle; name and contact at the left; paragraphs without bullets (a summary,
  a plain list of skills), copied line by line; coloured titles and lines; links without an underline; several layouts in one folder,
  each measured by itself. `tests/damage.py` damages 10 of these formats, and 19 folders whose files tell or write one thing in two
  ways, in 295 ways more.
- A page follows its stored résumé's place on the paper: centred where that one is centred, else as far from the top. How full it is
  is said on the page, in the report and by the command line (`full` in the record).
- A photo, a drawing or an underlined word on a stored résumé is named as left out. Text on a picture or on a coloured area: refused.
- Why a file cannot be used: one plain sentence with what to do next, without the names of program errors.
- "Leave out the coffee shop": where too little would be left, the answer says so (it said that not everything fits on one page).
- Version 3 of the pages: a page of an earlier version stays where it is, and the same job gets a new one when it is asked for again.

After two reviews that tried to break it:
- A line of the records cut off by a power failure no longer hides the others.
- A kept résumé that another program holds open for a moment stays approved; it is asked for again.
- The proofreader: where a reader ends a line is no difference; a line it typed too much is looked at once more.
- `engine.told_twice`: an auditor of the program that uses this package can note two lines as the same achievement.
- A stored file with two pages is told so.
- Two lines that stand together on one stored résumé are two achievements: an auditor that says otherwise is answered with that
  résumé, and nothing is noted. So no number of such notes can leave a job without a page. Where a page really is impossible, the
  reason names the section and the lines.
- A page an auditor refused is known again by its text: made once more, also for another job, it is refused at once, before anybody
  is asked about it.
- The proofreader compares words, not lines: a slip beside a line typed as two is one doubt about one row. The report names every
  doubt that was settled.
- A program that holds a file for a moment (a virus scanner, an open preview): reading, renaming and replacing are tried again for some
  seconds. A stored résumé that stays held ends the try; nothing is made from fewer résumés than there are.
- A check that breaks down (no memory left) says nothing about the page: it is proven once more, or later.
- Before anything is paid for: can the folder be written? What was paid counts for the day even when it cannot be written down.
- `engine.failed` counts every try of a job that was paid for in vain, also those that ended without a page. Each row of `costs.jsonl`
  names its job; each row of `index.jsonl` the page's fingerprints and the objection.
- A copy of a made page among the stored résumés is known under any name (`… (1).pdf`, `… - Copy.pdf`): by its content.
- For programs that use this package: `audit_content` takes what `proof.as_text` returns, now with the stored résumés of each line.

After a third review, which got two false pages and seven visibly different ones past all 29 points, in the new formats:
- **The stored page is the measure, row by row.** A page follows one file, and the proof lays the two beside each other: a row that
  stands on both must have as many texts, the same letters and colours, the same edges, the same bullet and the same lines under a
  title; a row of another file is measured by the rows of its kind. It was compared with what any of the files has. Three texts in a row,
  dates at a tab stop, stretched rows, contact details in two sizes, skills at another indent, two lines under a title: such a file is not
  followed, and one sentence names the row. Its lines are used on the pages of the others.
- **One job written in two ways is one job:** the same dates, and the name and role of the one among the words of the other (*Google /
  Software Engineer* and *Software Engineer, Google*). Where only the name is contained, both stand on a page only if one résumé shows
  both. A line that is a bullet in one file and a row with a bold name in another stands on a page once. The proof refuses the
  opposite by itself.
- **Nothing is torn apart:** a second bold row under a heading, the role in bold or the end of a long name, belongs to it, in the
  reader and in the proof. Where nobody can tell, the file is left out with a sentence.
- **A yes holds.** The rehearsal also makes pages with the lines of all files, some long, some short, some few. What the followed file
  does not have, a kind of distance or of heading, is taken by one rule or not used at all; two such cases stopped the program or were
  refused after the AI was paid. A line, a heading and the contact details are written in the letters and rows of the followed file,
  where it says the same.
- Lines are chosen by what the letters of the name and of the last row really reach above and below. One measure stood for all names, so
  with another name, or very few lines, no page came out of a choice that was right, or none was found for a file that fills one.
- No longer refused: two roles at one employer, or a job at your own school, where a résumé shows both (a page with the same name twice
  that none of your files has is refused as before); Times from 11 pt with a role in italics that begins with A; a file without lines
  under its titles beside one with lines; files of one or two rows for each heading beside each other; a row that ends inside a compound
  (*part-* / *time*). A word a program may have broken there (*in-* / *formed*) is not guessed: the file is left out, and that is said.
- Two files that differ only in their bullet, a ring in one and a dot in the other, are two formats; they were measured as one.
- Sentences with the next step: name and contact side by side, rings, squares, dashes and arrows as bullets, section titles that programs
  do not know or that are written unlike the others, letters set apart, two people (their names as they are written).
- `tests/test_by_chance.py`: storages, habits and relevances by chance; after a yes no page may be refused, have a job twice or a row
  unlike the stored one.

After a fourth review, which again got one thing told twice past all 29 points, in ever new spellings. The list of doubles has no
end, so the rule is turned round:
- **Together only when that is proven.** Two jobs, projects or schools that no single file shows together stand on one page only where
  they are plainly two: other months and no name in common, or not a word and not a line that speaks for one. *JPMorgan Chase* and
  *JP Morgan Chase & Co.*, *NDSU Bookstore* and *North Dakota State University Bookstore*, one project under two titles: the better one
  for the job is taken, and the storage says so. Two roles in the same months at one employer stay two entries; their lines are never
  mixed, also where a third file names the employer without a role. Two lines of different entries that share eight words in a row are
  never both chosen (that refused whole folders before). The proof finds all of it by itself.
- **One fact, one value.** A school's GPA stands on a page once, in the heading or in a line. The heading that is printed is the one the
  note names. *C++* and *C#* are two names. A line under two jobs, and two end dates of one job, are said.
- **The followed file is the model** for what is seen at a glance, too: its sections with their titles and their order (from the closest
  file only one it lacks), headings in one row or in two, the name in capitals or not. The proof compares a row letter by letter:
  small capitals or a name in two sizes are a no that says what to change; so is a space that differs in several places, and one
  place is a note.
- **No reason that is not true.** Joined letters (ligatures), bullets that end before the right edge and lines above the titles have
  sentences of their own. Rows of skills with space between the jobs, joined “ff”, “fi” and “fl”, and a bullet that needs the last step of
  squeezing are no longer refused. A second role without its employer above it leaves the file out, and that is said: such a page
  had read as a job at the employer before.
- **What two files write in two ways stops neither of them:** the lines of one job in another order (each page has the order of the file
  it follows), a degree in letters and in words (*B.B.A.*, *Bachelor of Business Administration*), a role turned round (*Clerk, Tickets*,
  *Ticket Clerk*), a line under a school that has two spellings, a GPA in the heading and in a line. A page that looked a few points
  too short before its ink was measured is no longer refused.
- Twice as fast: what is asked again and again of the same bytes is measured once.
- `storage_state`, `rehearsed` and the command line say each trial page (`say=`); the web page shows it while you wait.
- `tests/ordinary.py` tells one thing in two ways by chance, too, and knows which entries are one; its judge never may see both. The
  maker and the proof decide each in its own words whether two headings, two lines or two figures are one thing: 12,000 pairs of each
  by chance show that they agree.

After a fifth review. One thing still stood on a page twice, past all 29 points, where two files tell it under different titles; and a
heading in capitals stood among others that are not:
- **Under two titles it is still one thing.** An office, a prize, a certificate, a semester abroad or a voluntary post that is a heading
  in one file and a line in another (*Student Investment Club / Treasurer* and *Treasurer of the Student Investment Club*), or a line here
  and a line there: a page shows one of them, unless one file shows both. So with what the row of a degree says more (*Minor in
  Statistics*, *magna cum laude*) and a line says again. The whole name of a project is enough (*Award of the city for the Bus Stop
  Shade Study*). The storage names the pair. The proof finds each of them by itself.
- **The content auditor's word against a heading and a line counts** like that against two lines. It was dropped; now only a stored file
  that shows both settles it.
- *Campus Library* and *NDSU Libraries* share a word. Two jobs with the very same first and last month, which no file shows together,
  stay apart, whatever their names; two such projects may stand together, and that is said.
- **Headings are written in one way:** names in capitals or not, dates in the form of the file the page follows (*Jun 2025*, *Jun. 2025*,
  *June 2025*, *06/2025*, and the sign or word between two dates). *IBM* and *May 2027* tell nothing, they are always so. An entry only
  written otherwise is not used there, and the file's note names it.
- Long dates (*September 2022 – December 2022*) end at the right edge in Chrome, too. They ended 0.14 pt before it, and the whole format
  was refused.
- A note about two headings says what the pages really print. Capitals and the form of the dates are no difference of facts.
- An employer in capitals alone in its row (*NASA*) is an employer where the titles have a line under them and it has none. Elsewhere it
  could be a title: the file is left out, and the sentence names it and says to write its place beside it. It had said nothing, or that
  the file should be saved again. So also for a title without the line that the others have, and a title with nothing under it.
- `tests/ordinary.py` tells a thing under two titles by chance, too, with capitals and dates in other forms. Of 450 such pages 46 told a
  thing twice before and 130 had a row unlike the others; now none.

Tried at last with three résumés of one hand that tell their projects in three ways, the new rules kept the best lines away:
- **A heading that only says less fits any file.** A project with its name alone, or with a name and a place, stands on the page of a file
  that writes role and dates under its projects, as the first rows of such a heading; and where a section has no dates at all, the other
  sections of that file show how they stand. Headings with dates in one row still never stand among those in two.
- **A link is written like the links of the followed file, wherever they stand there.** One linked word in a line had refused the whole
  format of a file whose lines have no link. A line in a colour that the followed file has not is left off its pages, and that is said.
- The laboratory and the club of one university are two things, also where one of them has no dates: the school's name, or its first
  letters, says nothing about which it is.

After a sixth review, of these last three rules (a crash with projects that have no dates, and ordinary folders refused):
- **A line of another file never costs a file its format.** What the rehearsal finds unlike the followed file, an entry or a line of
  another one, stays off its pages, is named in the file's note, and the trial page is made again without it (`Bank.kept_off`, kept
  with the rehearsal). Only what is in the file itself can make it one that is not followed. A last trial page shows what stood on none.
- **Colours are compared by the place they have:** the name, the place, the role and the dates of a heading, a line under a job, a line
  of skills and a paragraph each with those of its kind, and links apart from all of them. A grey role had passed for grey dates, a
  whole line for one linked word. A link in the colour of the titles, or an address in the colour of links that leads nowhere, is no
  longer a reason against a file.
- **Dates behind a name** (*Food Survey | 01/2025 – 04/2025*, *Survey (Spring 2025)*) are dates: such a heading stands only on the pages
  of files that write theirs so. *HackMIT 2024* is a name.
- **Of the name of your school only the whole counts as nothing said**, its first letters (*UCF*, *TAMU*) or a short name in brackets, and
  only for projects and posts: a map of Ohio under two names is one map, though the school is Ohio State; and a job at the school's
  library that has its dates in one file only stays one job.
- The same summary in grey here and black there, contact details that only say less or more, an address that is a link in one file: each
  page has them as the file it follows. So with one line that stands under two entries, the coursework under a degree that has two
  names: grey on the pages of the grey file. It had stopped that format.
- A project or an employer in capitals alone in its row is no section title where the titles have another colour or size. With a bold
  row under it, nobody can tell a title that programs do not know from a name: the file is left out with that sentence.
- `tests/ordinary.py` has links, colours and short headings by chance, too.

After a seventh review by two: one looked for wrong pages that pass, the other for good files that are refused.
- **What stands in brackets behind a name tells two things apart:** *Hackathon (Spring 2024)* and *Hackathon (Spring 2025)*, *Class Project
  (Statistics)* and *Class Project (Public Speaking)*. One heading had stood above the lines of the other.
- **Every sign of an address counts.** *anna-berg@…* and *annaberg@…* passed as one, and the page could have the older one. An address
  behind the same words (*LinkedIn*, *Slides*) leads where most of your files lead, in a tie as in the newest one, and the storage names it.
- **A colour belongs to its section, and one coloured word is no colour for a line.** Where only the school is blue, no employer is.
- **Links are underlined, bullets and the lines under titles coloured as in the followed file,** not as in any of them. A link that lost
  its address but kept its colour, and a bold word in a colour of another file, are found by the proof alone, too.
- Contact details are the same details with dashes, *+1*, *Phone:* or *https://* and without; each page writes them as its own file does.
  Where a file has other details in other colours or links, that is said before anything is paid. Another town, a line such as *Open to work
  until June*, and a profile that only one file has are named.
- *Fall-Detection Wristband* and *May-Day Alert* are names, not dates. LEADERSHIP or VOLUNTEERING comes in from the closest file beside
  PROJECTS, under its own title, where that file has both.
- The note on what a file's pages never show is made by the program that chooses the lines: it names no line that the file has itself, and
  tells apart two entries of one name.
- What a rehearsal found is kept for the files *and* for which of them was saved last (that one is believed where two disagree), does not
  depend on the order in which a computer lists the files, and is made again when `formats.json` is not whole.

After an eighth review by the same two: 23 findings, a part of them made by the repairs of the seventh. Most came from rules that asked
for too much in one place and too little in another, so there are fewer special cases now:
- **Your school is one school,** whatever stands in brackets behind the degree and whichever grade a file has: a page could lack the
  university, or show the older grade. A school that all your files have must be on every page; the proof asks for it by its name.
- **Your phone number, e-mail address and profiles** are each those that most files have; in a tie those of the file saved last. The order
  in which a file writes them, and what the files are called, no longer decide.
- *LinkedIn* as a linked word and *linkedin.com/in/…* written out are one detail. A note on the contact lines says which pages show what,
  and that is what they show.
- **Links look as in the followed file:** its colour, and a line under those that have one there (its e-mail address only, for example).
  A black link among blue ones had passed, and a file was refused because of another file's black link. A line that hangs low, as LaTeX
  draws it under *p* and *g*, is an underline; a line under words that are no link is refused by the proof; each link of a heading
  counts by itself; a link of one letter (*X*) is a link.
- PROJECTS and ACADEMIC PROJECTS of two files are one section. *VOLUNTEER EXPERIENCE* stands newest first. The same post in a line of
  activities and in a section stands on a page once.
- The rehearsal also makes the page of a job that is closest to another file, where that one has a section this one lacks.
- `tests/test_two_ways.py` keeps each of these cases.

After a ninth review of the last rules only, by the same two and one who checked them: 15 findings, 13 of them corrected. (The
other two: a rule that is meant so, and a row that the maker's own check refuses already.)
- **Two degrees at one school are two, though only brackets tell them apart** (*Mathematics (M.Sc.)* and *Mathematics (B.Sc.)*). The
  repair before had taken them for one, and the bachelor's thesis stood under the master's degree. A grade, a minor, an honour and a
  month in brackets still make no second degree.
- **No degree is left out because the job does not ask for it.** Every school of the file a page is made like stands on it, and the proof
  asks for each; the newer degree of another file comes in wherever it can. Schools stand newest first, whichever file they are from:
  an old résumé with only the bachelor's degree was refused beside a newer one. A school without a line on that file may have none here.
- A link has the colour, and the line, that links have in such rows of the followed file: a plain e-mail address beside blue links in the
  body had let in a black link that nobody sees, and had cost another file its format.
- Two addresses at one site (*github.com/name* and *github.com/name/portfolio*) are two. An address that most files, or the newest, have
  given up stays on no page, though the newest file shows none. The proof counts the address behind a word, too.
- AWARDS and HONORS & AWARDS are one section. A line *Activities: …* among the skills is a list of activities.
- A small block or bar beside the text, too small to have been asked about, is refused: a dot is a bullet only in front of its text.

## 1.0.0 · 2026-12-22

**Asked for:** a program of its own that makes a résumé for each job from stored résumés: exactly their format, the most relevant
experiences, copied correctly, readable for applicant tracking systems, on strictly one page; an audit without tolerance; and a way
to say what should change.

**Done:**
- Web app, command line and Python package. The key, the model and the folder are set on the page.
- Every wording in every stored résumé is a candidate. Two wordings of the same achievement are never on one page.
- The audit: 12 checks that prove the finished PDF from the stored files alone, 14 checks of the maker, 3 auditors. `tests/damage.py`
  damages a good page in 62 ways; each is refused by the check meant for it.
- Feedback: a new version for each wish, audited like the first; wishes for every later résumé; versions to switch between.
- Every approved file is sealed and proven again right before it is used.
