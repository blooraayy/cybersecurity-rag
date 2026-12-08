Advanced Databases Universidad de León

# Lab 10. Building your golden set

**0. Objectives and preparation................................................................................................... 2**
0.1. What you will do ......................................................................................................................................2
0.2. Where you start from...............................................................................................................................3
0.3. Preparation (do it before the session).....................................................................................................3
**1. Your questions...................................................................................................................... 4**
1.1. Composition.............................................................................................................................................4
1.2. How to write a question...........................................................................................................................4
1.3. Questions with a filter..............................................................................................................................6
1.4. Cross-lingual questions.............................................................................................................................6
1.5. Questions with no answer in your corpus................................................................................................7
1.6. Checks and files........................................................................................................................................7
**2. The pool............................................................................................................................... 8**
2.1. How many documents are judged...........................................................................................................8
2.2. What you have to change in pool.py .......................................................................................................9
2.3. What you obtain.....................................................................................................................................10
**3. Relevance judgments.......................................................................................................... 10**
3.1. Your relevance criterion.........................................................................................................................10
3.2. How to judge..........................................................................................................................................11
3.3. The same answer, the same judgment..................................................................................................12
3.4. After judging: review your questions.....................................................................................................12
3.5. The judgments file..................................................................................................................................13
**4. Common mistakes.............................................................................................................. 13**
**Lab deliverable....................................................................................................................... 15**

1 / 15

-- page 1 --

## 0. Objectives and preparation

### 0.1. What you will do

In this lab you build the golden set of your project: the questions with which you will evaluate your system and the judgments that say which documents answer each of them (brief, Part 2, section 2). As in labs 8 and 9, the guide tells you **what you have to achieve** and **how to** **check that you have achieved it**; you should take how to do it from the previous labs (section

0.2) or look it up in the documentation. **First, you must write all the questions, and only then you search**, because a question that is retouched after seeing what the system returns no longer measures it (lab 6, section 5.2; brief, Part 2, section 2). In the laboratory session you have to complete section 1, which does not need your function retrieve(), and start sections 2 and 3 if you already have it working; if not, you will do them at home as soon as you finish it. The judgments of section 3 are finished at home (brief, Part 2, table 1), and section 4 lists the most common mistakes of this lab. **Towards the end of the session the instructor will come to your desk to see the first** **questions you have written.** Show them before you form the pool, because correcting a question after having judged it forces you to repeat its judgments.
## When you finish you must have:

- **about 50 questions written by you, not generated with an LLM**, of which at least 20 % are cross-lingual and at least 20 carry a filter, and **5 questions with no answer in your** **corpus**, which are kept apart (section 1). Using an LLM to write the questions is not allowed, and section 1 explains why;
- **the pool** of documents that must be judged for each question, formed with your function retrieve() in the three search modes (section 2);
- at home, **the relevance judgments** of all the documents of the pool, **made by you and not** **by an LLM**, with a criterion written beforehand (section 3).
## The relation of this lab with the project is as follows:

- The golden set is the reference with which you will measure the baseline and all the experiments (brief, Part 2, section 3), so a mistake in it affects everything you measure afterwards.
- It is assessed in criterion 5 of the rubric, together with the evaluation (brief, Part 2, section
5), and it is described in the section “Golden set: how you built it, your relevance criterion and its composition” of your report (brief, Part 2, section 4).
- The files of the golden set are part of the final submission, in the format fixed in this guide (brief, Part 2, section 4).
2 / 15

-- page 2 --

### 0.2. Where you start from

You do not need to start from scratch working on this lab. Some tasks have already been done, or at least started, in previous labs. Table 1 shows what you can reuse.

**Table 1.** <u>What you need in this lab and where it comes from.</u>

|What you need|What you reuse and where it is|What changes in your project|
|---|---|---|
|Writing the questions|The rules for writing questions and the file queries.csv (lab 6, section 5.2)|There are about 50 questions instead of 20, on your corpus, with more minimums and with the guidelines of section 1.|
|Reviewing the questions you already have|The 5 example questions of your proposal and the feedback you received on them|You correct them before adding them to the golden set.|
|Writing the questions with a filter|Your filters and their selectivity on the chunks (lab 8, section 1.3)|At least 20 questions carry a filter on your metadata (brief, Part 2, section 2).|
|Writing the cross- lingual questions|The definition of a cross-lingual question (brief, Part 1, section 3) and the queries across languages of lab 6 (section 5.2)|At least 20 % are cross-lingual, and you have to check that they really are (section 1).|
|Writing the questions with no answer|The abstention of the system when the corpus does not contain the answer (lab 7, section 4)|You write 5 questions with no answer in your corpus, which are kept apart.|
|Identifying the documents|The stable identifier of each document (lab 8, section 1.2)|It is the identifier with which the questions and the judgments are written.|
|Forming the pool|Pooling and the program pool.py (lab 6, section 5.3); your function retrieve() with the three modes and how to force exact search (lab 9, sections 3.2 and 2.4)|You have to adapt pool.py yourselves, and the pool is formed with exact search (section 2).|
|Judging relevance|The relevance judgments and the criterion written before judging (lab 6, section 5.3)|You judge the documents of your corpus, and the judgments are manual (section 3).|

### 0.3. Preparation (do it before the session)

Come to the laboratory with all this done:

**1. The feedback on your proposal at hand**, with the comments on your example questions.
**2. The list of your filters at hand**, with their selectivity on the chunks (lab 8, section 1.3).
**3. A convenient way of reading the documents as they are in your database**, for example a query that shows the text of a document from its identifier, because the questions are written by reading the documents.
**4. The number of documents of your corpus in each language**, and a way of knowing whether the same topic or the same work is in more than one language, because you will need it for the cross-lingual questions.
**5. Your function retrieve() with the three modes and with filters** (lab 9, section 3). Even if you have not finished it, you will be able to do the whole of section 1.
**6. The bdav-pg container running**, and the connection from Python working.
3 / 15

-- page 3 --

## 1. Your questions

In this section you write the questions of the golden set and save them in a file **before you** **run any search with them**. The examples of this section are invented and correspond to an imaginary corpus of articles about cinema.

### 1.1. Composition

Your golden set has **about 50 questions**, which is the usual size in retrieval evaluations and the one lab 6 recommended (section 5.1), and it must meet the following requirements (brief, Part 2, section 2):

- **at least 20 % are cross-lingual**, that is, at least 10 if you write 50 (section 1.4);
- **at least 20 carry a filter** on your metadata (section 1.3);
- A question may be cross-lingual and carry a filter at the same time, and then it counts for both minimums. Besides the minimums, look for **variety**, because it is what the rubric values (brief, Part 2,
section 5, criterion 5). We recommend distributing the questions among all the languages of your corpus, mixing questions about a specific document with questions about a topic, and mixing questions that name what they ask about with others that describe it without naming it. A question about a topic is one that several documents answer, **each of them on its own**; it is not a question that forces you to combine several documents to answer it, which is precisely what you must avoid (section 1.2, guideline 4). If your corpus has a third language, include cross-lingual questions that use it, because it is valued within criterion 5.

The **5 questions with no answer in your corpus** are kept apart and do not count for any of these figures (section 1.5).

### 1.2. How to write a question

Each question is **born from a document** of your corpus, which we will call its **source** **document**. The procedure is always the same: you read a document as it is in your database, you find in its text a fact that someone might want to know, you write the question as that person would write it, who has not read the document, and you write down the identifier of the source document (lab 8, section 1.2).

Table 2 gathers the guidelines that avoid the most common mistakes when writing

evaluation questions.

**Table 2.** Guidelines for writing the questions.

|Guideline|Why|NOT like this|Like this|
|---|---|---|---|
|1. Start from a|The answer must be in the|A question about the|A question whose|
|document you have|stored text. What was in a|number of awards of a|answer you have read in|
|read as it is in your|table, an infobox or an image|film, when the list of|a paragraph of the stored|
|database.|of the source may have disappeared in the cleaning (lab 8, section 1.1).|awards was a table that your cleaning removed.|document.|
|2. Ask for a specific fact of a little-known document, not for general knowledge.|If an LLM answers without the corpus, you will not be able to tell whether retrieval contributes anything (brief, Part 1, section 5.1).|“Who directed Psycho?”|“Why did the ending of the first sound film of a regional studio have to be shot again?”|

4 / 15

-- page 4 --

|Guideline|Why|NOT like this|Like this|
|---|---|---|---|
|3. Do not give the document away: neither its title, nor identifiers, nor exact figures, nor copied sentences, nor “according to the article…”.|With the words of the document in the question, full- text search finds it without understanding anything, and the question no longer distinguishes one mode from another (lab 6, section 5.2).|“According to the article History of silent cinema in Galicia, how many of the 1,243 cinemas closed?”|“What happened to village cinemas when sound arrived?”|
|4. One document must answer it on its own.|Relevance is judged document by document (brief, Part 2, section 2). If the answer has to be composed from several, it is not possible to say which ones are relevant.|“Compare the use of colour in two directors of the sixties.”|“Which colour process did a director use in his first colour film, and why did he choose it?”|
|5. It must not be answered with text repeated in many documents.|Legal notices, credits or headers appear identical in dozens of documents (lab 8, sections 1.1 and 4.1); all of them would be equally relevant and the metrics would mean nothing.|“Under which licence is the record of the film published?”|A question about the content that is specific to the document.|
|6. Write it as a user would: short, with a single fact, and understandable on its own.|Real questions are brief; a question with three facts or with “this film” does not look like any real search.|“In which year was this film released, who composed its music and how many copies were distributed?”|“Who composed the music of the first animated film shot in Portugal?”|
|7. Write it before searching, and do not retouch it afterwards.|A question adjusted to what the system returns well measures the question, not the system (lab 6, section 5.2; brief, Part 2, section 2).|Changing a word of the question because that way the document comes out first.|Saving the questions in the file and not touching them when you see the results.|

Before adding the five questions of your proposal to the golden set, review them with these guidelines and with the feedback you received, and change the ones that do not meet them.

**DO NOT USE AN LLM TO WRITE THE QUESTIONS.** You must write the questions of the golden set yourself (brief, Part 2, section 2), and **generating them with an LLM is** **not allowed**, neither all of them nor a part.

There are three reasons. The **first** is that an LLM that is given a document usually returns questions that repeat its words and its title, which is precisely what guideline 3 forbids. The **second** is that the golden set is the reference of all your measurements, and questions that you have not thought out yourselves are a reference you do not know. The **third** is that in the presentation you may be asked to explain from which document a specific question came and what you wanted to check with it. There are only two permitted uses of an LLM in this lab: **translating** a text written in a language you do not read, in order to understand it, and **checking guideline 2** as indicated below.

**How to check guideline 2 (Table 2).** Ask your Ollama model the question **without giving** **it any context**, as in lab 7. If it answers it correctly, it is general knowledge and it is of no use to you: look for a less-known fact.

5 / 15

-- page 5 --

### 1.3. Questions with a filter

A question with a filter includes a condition that is not solved by meaning, but with the metadata of your database (brief, Part 2, section 2). Write the question as a user would, **with** **the condition in words**, and write down separately the corresponding filter. For example:

- Question: “How were the space scenes filmed in the science-fiction films of the 1980s?”
- Filter: release year between 1980 and 1989; genre: science fiction. Bear in mind these requirements:
- The filter uses your metadata and **it is selective**: if almost all your documents meet the condition, the filter changes nothing and the question is useless to evaluate it (brief, Part 2, section 2). Use the selectivities you computed in lab 8 (section 1.3).
- **The source document meets the filter.** It seems obvious, but it stops being so when a field means different things depending on the type of document, such as a year that is the year of birth for people and the year of release for works.
- **The filters vary** from one question to another, in the fields and in the selectivity. Twenty questions with the same filter evaluate a single filter.
- A filter that only fixes the language does not count among the 20, and it is never used to turn a question into a cross-lingual one (section 1.4). **How to check it.** For each filter, count with an SQL query how many documents meet it, and check that the source document is among them. If almost all of them meet it, or none, change the filter.
### 1.4. Cross-lingual questions

A cross-lingual question is asked in one language while its answer is in documents written in another (brief, Part 1, section 3). In this project the definition is strict: **a question is cross-lingual if none of the documents that answer it is in the language of the question.** If there is a document in the language of the question that also answers it, the search does not need to cross languages to succeed, and the question does not measure what it is meant to.

Marking as cross-lingual a question that is not is a very **common mistake**, and it is almost always due to one of these three **reasons**:

- the same entity has a document in each language, as happens with many Wikipedia articles;
- the corpus includes the same work in two languages, because one is a translation of the other;
- the fact you ask about is also told, in passing, in another document in the language of the question. Therefore, before taking a question as cross-lingual, **check that no document in the**
**language of the question answers it**. Write two or three cross-lingual questions more than you need, because some of them will stop being so when you judge the results (section 3).

Obtaining a cross-lingual question by adding a language filter to it is not allowed: that does not make it cross-lingual, it only hides the documents that show it is not.

**How to check it.** Search in your database, only among the documents in the language of the question, for the key words of the answer, and read what appears. If your documents have an identifier shared across languages (for example, Wikipedia articles about the same entity share their <u>Wikidata identifier</u>), check also that the source document has no version in the language of the question. This search is for checking the question, not for retouching it (guideline 7). 6 / 15

|Advanced Databases||Universidad de León|
|---|---|---|
|Write also nothing.|1.5. Questions with no answer in your corpus These questions|5 questions whose answer is not in your corpus, distributed among its languages. They will be used to check whether your system abstains when it has nothing to answer with, which is what you saw in lab 7 (section 4). They must be on the same topic and in the same style as the others: a question on another topic stands out by itself and checks are not part of the golden set : they have no relevant documents, so they cannot be used to measure retrieval, they do not count for the 50 or for the minimums, and nothing is judged for them. They are saved in a separate file (section 1.6).|
|How to check it.|measurement of retrieval.|When you have your function retrieve(), run each of them in the three modes and read the first results to confirm that none answers it. With these questions you may search after writing them and change them if necessary, because they take part in no|
|1.6. Checks and files 1. 2. 3. document? 4. 5. single fact? 6. Table 3.|Go through this list with Save the questions in Columns of questions.csv.|each question before accepting it. All the answers must be “yes”: Have I read the source document in my database, and is the answer in its text? Does my local model fail when I ask it the question without context? Is the question free of titles, identifiers, exact figures and sentences copied from the Does one document answer it on its own, and with text that is not repeated in many others? Is it understandable on its own, without having read anything before, and does it ask for a If it carries a filter, does the source document meet it, and is the filter selective? If it is cross- lingual, have I checked that no document in the language of the question answers it? questions.csv, with one row per question and these columns:|
|Column|Content||
|query_id|Number of the question.||
|query|The question.||
|query_language||Language in which the question is written (es, en…).|
|cross_lingual||1 if it is cross-lingual, 0 if not (section 1.4).|
|filters||The filter in JSON, or empty if it carries none. The keys are the ones your function retrieve() accepts; document them in the README of your code.|
|source_doc For example:|for in lab 8 (section 1.2) 1989}",eswiki:90417|The identifier of the source document. It is the stable identifier you were asked, not the internal numeric key of your table. query_id,query,query_language,cross_lingual,filters,source_doc 1,¿Qué pasó con los cines de pueblo cuando llegó el sonoro?,es,0,,eswiki:482113 2,How were space scenes filmed in the 1980s?,en,1,"{""year_from"": 1980, ""year_to"": 7 / 15|

-- page 6 --

The questions with no answer go in **unanswerable.csv**, only with the columns query_id (which should be U1 to U5, so that they are not confused with those of the golden set), query and query_language.

|MANDATORY FORMAT OF THE FILES.|All the CSV files of this lab are saved in|
|---|---|
|UTF-8, with (brief, Part 2, section 4). them by reading them from Python.|the comma as separator and with the header row with the exact column names of this guide. It is not a recommendation: they are the files of your final submission Be careful if you open them with Excel: with the Spanish settings it may save them with a semicolon as separator and spoil the accents and the characters of other languages. Check|

When you have your first questions written, **show them to the instructor**, who will come to your desk towards the end of the session, and do not form the pool until you have saved all of them in questions.csv.

## 2. The pool

To know which documents answer a question you would have to read the whole corpus, and that is not possible. **The solution you saw in lab 6 (section 5.3) is *pooling***: for each question, the first results of the search methods being compared are gathered, and only that set, which is the **pool**, is judged. **Judging** a document means deciding, by reading it, whether it answers the question, and writing it down if it does or not (with a 1 or a 0 respectively); it is what you did in lab 6 (section 5.3). In your project the search methods are the three **search** **modes of your function retrieve()** (vector, full-text and hybrid), and what is judged are **documents**, not chunks (brief, Part 2, section 2).

Form the pool **when you have all the questions saved in questions.csv**, and not before (section 1).

### 2.1. How many documents are judged

From each question and each mode, **the first 5 different documents** are kept, with the filter of the question if it carries one. Gathering those of the three modes gives at most 15 documents per question, and usually fewer, because the modes partly coincide (lab 6, section

5.3). To them the source document of the question is added, if it is not already among them (section 2.2, change 4). With 50 questions, expect around 400 or 500 question-document pairs to judge; it is an estimate, and in your corpus it may be different. This decision has two consequences that you must know and explain in your report. The first is that a document that no mode returns among its first 5 is not judged and counts as non-relevant, even if it is relevant, so you will never know all the relevant documents of a question (lab 6, sections 5.3 and 5.4). The second is that your judgments only cover the first 5 positions of each mode. Five is the number of documents you take from each mode, **not a number of** **relevant documents you have to reach**: if most of them do not answer the question, you write a 0 for each and you do not look for more.
8 / 15

-- page 8 --

**WHY 5 AND NOT 10.** A pool of 10 documents per mode would be better: it would cover up to the tenth position and would leave fewer documents unjudged. We have reduced it to 5 because the pool of 10 means twice as many judgments and, with the time left in the course, it would increase the temptation to hand the judgments over to an LLM. **That is not** **advisable at all, and it is not allowed** (section 3). Judgments that you have not made yourselves are **unreliable judgments**: nobody has checked whether they are correct, and all the metrics of your project are computed against them. A smaller pool judged with care is preferable to a larger one judged without reading.

### 2.2. What you have to change in pool.py

Start from the program pool.py of lab 6 (section 5.3), which uses your function retrieve(), and adapt it to your project. We do not give you an adapted version: you have to make these six changes yourselves and check each one.

**1. Documents of your corpus.** The program of lab 6 identifies each law by its CELEX
number and its language, and takes the titles from the catalogue of laws. Yours must identify each document by **its stable identifier, the one you were asked for in lab 8 (section 1.2)**, and take from your documents table the title, or the field that best describes it, and its language.

**2. Exact search.** The pool is formed with exact search, which is that of the baseline (lab 9,
section 2.4), even if you have an index built on the embeddings. If you form it with the index, you will judge documents that the baseline may not return, and you will miss others that it does return. The GIN index of full-text search is not approximate, so you may use it.

**How to check it.** Run EXPLAIN on the vector query as your program runs it, in the same session, and check that the plan does not use the index on the embeddings (lab 9, section

2.4).
**3. Five different documents per mode.** The program of lab 6 asks for 10 chunks and keeps
the first 5 different laws. In your corpus that may not be enough: if the documents are long, the first 10 chunks may belong to two or three documents. Ask for as many chunks as needed to gather 5 different documents, or until the mode returns no more results.

**How to check it.** Count how many documents each mode contributes in each question. They must be 5, except when the mode has no more results, which is frequent in full-text search and in cross-lingual questions (lab 6, section 3.5). If a mode contributes fewer than 5, check that this is the reason, and not that you have asked for too few chunks.

**4. The source document.** Add to the pool the source document of each question (the
column source_doc), **already marked as relevant**, whether or not any mode has returned it. It is added **in addition to** the 5 documents of each mode, without removing any of them: if a mode had already returned it, the row already exists and you only have to mark it; if not, it is one more row. You wrote the question from it, so you know that it answers it. Without this change, a question whose source document no mode finds would be left with no relevant document.

**How to check it.** Each question must have in the pool a row with its source document and with a 1 in the relevance column.

**5. Judging without knowing where each document comes from.** As in lab 6, the file you
are going to judge must not say which mode found each document or in which position, so that

9 / 15

-- page 9 --

you do not favour any of them without meaning to. That information is kept in another file, which you do not need to open in order to judge but which **you must keep**.

**How to check it.** Open the file you are going to judge: it must have no columns for the mode or the position, and the order of the rows of a question must not be the order in which the results came out.

**6. Not losing the judgments already made.** The program of lab 6 writes the file again
with the relevance column empty every time it is run. You are going to run it more than once: when you add or change questions (section 3) and when you try new configurations in the experiments. Your program must **keep the judgments that already exist and add only the** **new pairs of question and document**, with the relevance empty.

**How to check it.** Judge two or three rows, run the program again and check that those judgments are still there. Do it before you start judging in earnest, and save a copy of the file from time to time.

### 2.3. What you obtain

At the end of this section you have two files, in the mandatory format of section 1.6:

- **the file you are going to judge**, with one row for each pair of question and document: the question, the identifier of the document, its title, its language, the best-placed chunk of that document and the relevance column, empty except for the source documents;
- **the record of which mode found each document and in which position**, which is not edited. You may keep the names of lab 6 (pool_to_judge.csv and pool_runs.csv). Neither of
them is yet the judgments file of your golden set, which comes out of the first one when you finish section 3.

## 3. Relevance judgments

In this section you judge all the pairs of question and document of your pool. They are **manual** judgments: you make them yourselves, by reading. It is the longest part of this lab; you start it in the laboratory if you have time and you finish it at home (brief, Part 2, table 1). **The** **judgments have to be finished when lab 11 starts**, because in it the baseline is evaluated with them (brief, Part 2, table 1).

### 3.1. Your relevance criterion

Before judging the first document, **write your relevance criterion** in one or two sentences, as you did in lab 6 (section 5.3), and save it in a text file. The judgment is binary: a 1 **if the** **document** answers the question and a 0 if it does not. Your criterion has to say what “answers” means in your corpus, and above all what you do in the doubtful cases, for example:

- a document that deals with the same topic as the question, but does not contain the fact that is asked for;
- a document that contains only a part of the answer;
- a document that contains the answer in passing, in one sentence, although it deals with something else.
10 / 15

-- page 10 --

There is no single correct criterion, but yours has to be **explicit and always applied in the** **same way**, because it is what the rubric values (brief, Part 2, section 5, criterion 5), and you have to describe it in your report (brief, Part 2, section 4). If while judging you discover that the criterion does not work for some case and you change it, review with the new criterion the judgments you had already made.

### 3.2. How to judge

For each row of the file, read the question, the title of the document and the chunk that accompanies it, and decide with your criterion. Bear in mind that what you judge **is the** **document**, not the chunk: the chunk is only the best-placed one of that document, and the answer may be elsewhere (lab 6, section 5.3).

Therefore, **if the chunk does not answer the question, open the document before** **writing a 0**: if the document answers it somewhere else, the judgment is a 1. You do not need to read it all, because it is enough to search inside it for the key words of the answer and read the passages where they appear. If you wrote a 0 looking only at the chunk, the same document would be relevant or not depending on which chunk you happened to see, and your judgments would no longer be consistent.

Judging by document has a limitation that you must know and mention in your report. When your system retrieves the right document through a chunk that does not contain the answer, the retrieval counts as a hit, but the language model receives that chunk and cannot answer with it. The metrics by document say whether your system finds the document, and not whether it delivers to the model the passage it needs.

Even so, relevance is judged by document for two reasons. The first is that **it is the only** **reference that remains valid when you change the chunking**: in the chunking experiment you will compare the baseline with another strategy (brief, Part 2, section 3.1), the chunks of one and the other will be different, and judgments made by chunk would be of no use for the second. The documents, on the other hand, keep their identifier (lab 8, section 1.2), and that is why you will be able to measure both with the same judgments. The second is that **it lets you** **separate the types of failure**. When an answer comes out wrong, there may be three causes: the document was not found, it was found but through a chunk that does not contain the answer, or the right passage arrived and the model used it badly. The judgments by document isolate the first one, because if the document is not retrieved, neither is the passage; the other two are seen when checking the generation, which is what you will do in lab 11 (brief, Part 2, table 1).

Do not leave any row unjudged, and do not look at the file that says which mode found each document. If a document is in a language you do not read, you may translate it with a translator or with an LLM in order to understand it, but you make the judgment.

11 / 15

-- page 11 --

## YOU MAKE THE JUDGMENTS, NOT AN LLM. Handing the relevance judgments

**over to an LLM is not allowed**, neither all of them nor a part, nor is using it to “review” them. Doing so is not advisable at all, for three reasons:

**1. They would be unreliable judgments.** Judgments that you have not read are a reference that nobody has checked, and all the metrics of your project, those of the baseline and those of the experiments, are computed against it. If the reference is wrong, everything you measure afterwards will be wrong, and you will not know it.
**2. The criterion would no longer be yours.** The rubric values that your relevance criterion is explicit and consistent (brief, Part 2, section 5, criterion 5), and a model does not apply your criterion, but its own.
**3. It would be circular.** You would be using a language model to decide whether a system whose last piece is another language model is right. **In the presentation you will be asked to justify specific judgments of your file**: why a document you marked with a 1 answers its question, and why another one you marked with a 0 does not. The only permitted use of an LLM in this section is **translating** a text you cannot read.
### 3.3. The same answer, the same judgment

If two documents contain the same answer, **both receive the same judgment**. It is easy to mark only the source document and overlook the others, and it is a very common mistake in three situations:

- different documents with almost identical texts, such as two records of the same product or two versions of the same piece of news;
- the same work in two languages, when your corpus includes translations;
- the same entity with a document in each language. This rule admits no exceptions for convenience. In particular, if the document that also
answers is in the language of the question, it is relevant, even if that means that the question stops being cross-lingual (section 3.4).

### 3.4. After judging: review your questions

When you have all the judgments, check your questions again with them.

**The cross-lingual ones.** A question is cross-lingual if none of its relevant documents is in the language of the question (section 1.4). For each question you marked as cross-lingual, look at the language of the documents you have judged with a 1. If any of them is in the language of the question, **the question stays in the golden set, but with a 0 in the column cross_lingual**. Changing that judgment to 0 so that the question remains cross-lingual is not allowed.

**The minimums.** Count again how many cross-lingual questions and how many questions with a filter you have. If you have fallen below 20 % of cross-lingual questions, write the missing ones with the guidelines of section 1, add them to questions.csv, run your pool program again, which must not delete the judgments already made (section 2.2, change 6), and judge the new rows.

**The defective questions.** While judging you may discover that a question breaks one of the guidelines of section 1.2: for example, that its source document does not actually contain the answer, or that it is answered with a text that is repeated in dozens of documents. You may replace it with another one, because the set is not frozen until the end of lab 11 (brief, Part 2, 12 / 15

-- page 12 --

section 2), writing down which one you have changed and why. What you may **not** do is change a question because your system does not solve it: a well-written question that the system fails is precisely what the golden set has to contain (section 1.2, guideline 7).

### 3.5. The judgments file

When you have finished, save the judgments in **judgments.csv**, in the mandatory format of section 1.6, with one row for each judged pair and these columns:

<u>Table 4. Columns of</u> judgments.csv.

|Column|Content|
|---|---|
|query_id|The number of the question in questions.csv.|
|doc_id|The stable identifier of the document (lab 8, section 1.2).|
|relevant|1 if the document answers the question, 0 if not.|

## For example:

```
query_id,doc_id,relevant
1,eswiki:482113,1
1,eswiki:77120,0
1,enwiki:3350912,1
```
**Save the judgments with a 0 too**, and not only the relevant ones. If you saved only the relevant documents, later on you would not be able to distinguish a document you judged as non-relevant from one you have never judged, and you would have to judge them all again.

As we do not give you a program that checks the golden set, check it yourselves. All this has to hold:

**1.** The files are read correctly from Python: UTF-8, comma as separator and header with the exact names.
**2.** Each question of questions.csv has at least one row in judgments.csv, and all the rows have a 0 or a 1.
**3.** The source document of each question is in judgments.csv with a 1.
**4.** All the document identifiers exist in your documents table.
**5.** At least 20 % of the questions have a 1 in cross_lingual, and none of them has a relevant document in the language of the question.
**6.** At least 20 questions carry a filter, the filter is not only a language filter, and their source document meets it. With those same counts, prepare a **summary of the composition** of your golden set: how many questions it has in total and in each language, how many are cross-lingual, how many carry a filter, how many judgments you have made and how many relevant documents there are per question, on average. You need it for the deliverable of this lab and for your report (brief, Part 2, section 4).
## 4. Common mistakes

Tables 5 and 6 show a summary of the most common mistakes made when building a golden set: table 5, those made when writing the questions, and table 6, those made when

13 / 15

-- page 13 --

forming the pool and when judging. Go over them before you submit, because almost none of them gives an error message.

**Table 5.** Common mistakes when writing the questions.

|Mistake|What happens|Where it is explained|
|---|---|---|
|Writing the question without having read the document in the database|The source document does not contain the answer, or it contained it in a table that is no longer there|Section 1.2, guideline 1|
|Asking for general knowledge|The model answers without the corpus, and there is no way to tell whether retrieval contributes anything|Section 1.2, guideline 2|
|Repeating in the question the title, an identifier, an exact figure or sentences of the document|Full-text search succeeds without understanding the question, and the question does not distinguish one mode from another|Section 1.2, guideline 3; lab 6, section 5.2|
|Writing essay or comparison questions|The answer has to be composed from several documents, and it is not possible to say which ones are relevant|Section 1.2, guideline 4|
|Writing or retouching the questions after seeing the results|The golden set measures the questions, not the system|Section 1.2, guideline 7|
|Generating the questions with an LLM|They repeat the words of the document, and you will not be able to explain in the presentation where each one comes from|Section 1.2|
|Using a filter that is hardly selective, always the same one, or that the source document does not meet|The question does not evaluate the filter, or it is left without its relevant document|Section 1.3|
|Marking as cross-lingual a question that is also answered in the language of the question, or forcing it with a language filter|The cross-lingual questions do not measure retrieval across languages|Section 1.4|
|Mixing the questions with no answer with those of the golden set|There are questions with no relevant document, and retrieval cannot be measured with them|Section 1.5|
|Saving the CSV files with Excel without checking them|The separator changes, and the accents and the characters of other languages are spoiled|Section 1.6|
|Using the internal key of the table instead of the stable identifier|After a new ingestion, the questions and the judgments point to other documents|Section 1.6; lab 8, section 1.2|

**Table 6.** Common mistakes when forming the pool and when judging.

|Mistake|What happens|Where it is explained|
|---|---|---|
|Forming the pool before having all the questions written|The missing questions are written after having seen results|Sections 1 and 2|
|Forming the pool with the index instead of with exact search|Documents different from those the baseline returns are judged|Section 2.2, change 2|
|Asking for too few chunks when forming the pool|Some modes contribute fewer than 5 documents without any warning|Section 2.2, change 3|
|Running the pool program again without protecting the judgments|The judgments already made are lost|Section 2.2, change 6|
|Handing the judgments over to an LLM, or using it to review them|The reference of all the metrics is a file that nobody has checked and that you will not be able to justify in the presentation|Sections 2.1 and 3.2|

14 / 15

-- page 14 --

|Mistake|What happens|Where it is explained|
|---|---|---|
|Judging without a written criterion, or changing it halfway without reviewing what came before|The judgments are not consistent with one another|Section 3.1|
|Writing a 0 looking only at the chunk|The same document is relevant or not depending on the chunk that is shown|Section 3.2|
|Marking only the source document as relevant|Other documents with the same answer are left as non-relevant, and cross-lingual questions appear that are not|Section 3.3|
|Changing a judgment to keep a cross- lingual question, or changing a question because the system fails it|The golden set is adjusted to the system it has to measure|Section 3.4|
|Saving only the relevant documents|A document judged as non-relevant cannot be distinguished from one that has not been judged|Section 3.5|

## Lab deliverable

Submit it on Ágora at the latest on **Tuesday 8 December at 23:59**. It will **NOT** have a grade, but it lets the instructor follow how each project is progressing and warn you in time if something is not going well, so submit what you have, even if it is not final, in a single compressed file (.zip) with:

- questions.csv and unanswerable.csv (section 1.6);
- judgments.csv, or the pool file with the judgments you have made so far if you have not finished yet (sections 2.3 and 3.5);
- your relevance criterion, in a text file (section 3.1);
- the summary of the composition of your golden set (section 3.5);
- your pool program, with the changes of section 2.2. Remember also two things:
- **The judgments have to be finished when lab 11 starts**, on Wednesday 9 December, and the golden set is frozen at the end of that session: from then on you will not be able to change the questions (brief, Part 2, section 2).
- The alternative chunking forces you to compute again the embeddings of your whole corpus, and the brief asks you to start it at home between labs 10 and 11 (brief, Part 2, section 3.1).
15 / 15

-- page 15 --
