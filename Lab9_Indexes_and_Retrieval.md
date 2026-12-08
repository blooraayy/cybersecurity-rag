Advanced Databases Universidad de León

# Lab 9. Indexes and retrieval on your corpus

**0. Objectives and preparation................................................................................................... 2**
0.1. What you will do ......................................................................................................................................2
0.2. Where you start from...............................................................................................................................2
0.3. Preparation (do it before the session).....................................................................................................3
**1. Before you build any index.................................................................................................... 3**
1.1. Are your vectors normalised?..................................................................................................................3
1.2. The sample of queries..............................................................................................................................4
1.3. Exact search as the reference..................................................................................................................4
**2. Indexes on your corpus......................................................................................................... 5**
2.1. IVFFlat.......................................................................................................................................................5
2.2. HNSW........................................................................................................................................................5
2.3. Comparison at the same recall.................................................................................................................6
2.4. Your decision............................................................................................................................................6
**3. At home: your retrieve() and your answer()........................................................................... 7**
3.1. The full-text column for your languages..................................................................................................7
3.2. The three modes......................................................................................................................................7
3.3. Filters and the silent failure of HNSW......................................................................................................7
3.4. Your answer()...........................................................................................................................................8
**4. Common mistakes................................................................................................................ 8**
**Lab deliverable......................................................................................................................... 9**

1 / 9

-- page 1 --

## 0. Objectives and preparation

### 0.1. What you will do

In this lab you build and measure the indexes on your full corpus, and you adapt to your project the retrieval of labs 6 and 7. As in lab 8, the guide tells you **what you have to achieve** and **how to check that you have achieved it**; you should take how to do it from the previous labs (section 0.2) or look it up in the documentation.

In the laboratory session you have to complete the tasks asked in sections 1 and 2, because measuring indexes is where it is easiest to get the methodology wrong and where being able to ask will help you most. Section 3, in which you adapt your functions retrieve() and answer(), is work for home, and section 4 lists the most common mistakes of this lab. When you finish you must have:

- checked **whether the vectors of your model are normalised**, and decided with which distance operator and with which operator class you build the indexes (section 1);
- **exact search and the IVFFlat and HNSW indexes** measured on your full corpus and compared at the same recall, and a reasoned decision on **whether you would use an index** **at your scale, and which one** (section 2);
- at home, **your function retrieve()** with the three search modes and with filters, and **your** **function answer()**, working on your corpus (section 3).
## The relation of this lab with the project is as follows:

- What you measure in section 2 is the mandatory experiment on indexes (brief, Part 2, section 3.1). It is assessed in criterion 3 of the rubric and reported in the section “Indexes: measurements and decision” of your report.
- Section 3 is the basis of criterion 4 and of the section “Retrieval and hybrid search” (brief, Part 2, sections 4 and 5).
### 0.2. Where you start from

**Table 1.** What you reuse from the previous labs.

|Lab and section|What you reuse|What changes in your project|
|---|---|---|
|Lab 2, sections 1.1 and 1.3|The distance operators of pgvector and their equivalence with normalised vectors|You have to check it with your model (section 1).|
|Lab 3, sections 4 to 7|Queries and ground truth, creation of the IVFFlat index, probes, recall and median latency|The queries come from your corpus, and lists is recomputed for your number of rows.|
|Lab 4, sections 3 to 6|Building HNSW, sweeping ef_search and comparing at matched recall|Your corpus and your dimension; m and ef_construction keep their default values.|
|Lab 6, sections 1.2 and 4.4|The function retrieve() and your retriever with three modes|Your tables, your metadata and the query convention of your model.|
|Lab 6, sections 2.2 and 2.4|Selectivity of a filter and the silent failure of HNSW with filters|Your filters, with the selectivity you computed in lab 8 (section 1.3).|
|Lab 6, sections 3.3 and 4.3|Generated tsvector column, GIN index and RRF fusion in a single SQL query|One text search configuration for each language of your corpus.|
|Lab 7, sections 2.2 and 3.2 to 3.3|The complete pipeline answer() and the check of the citations|The source that is cited is the “document” of your corpus.|

2 / 9

-- page 2 --

### 0.3. Preparation (do it before the session)

Come to the laboratory with all this done:

**1. The full ingestion finished**, and the checks of lab 8 (section 5.3) repeated on the whole corpus. The indexes are built and measured on the full corpus, so without the ingestion finished you will not be able to do this lab (brief, Part 2, section 1).
**2. No index created on the embeddings column** (lab 8, section 2.2).
**3. The number of chunks of your table written down**, in total and per language, because you will need it to compute the parameters of the indexes.
**4. The code with which you measured in labs 3 and 4 at hand**, because the methodology is the same.
**5. The list of your filters at hand**, with their selectivity on the chunks (lab 8, section 1.3).
**6. The bdav-pg container running**, and the connection from Python working.
## 1. Before you build any index

The measurements of section 2 are only useful if you have first fixed three things:

1. with which **distance** you compare the vectors,
2. with which **queries** you measure, and
3. which are the **correct results of each query**. Fix them now and do not change them between one index and another, because two measurements made with different queries cannot be compared.
### 1.1. Are your vectors normalised?

In lab 2 (sections 1.1 and 1.3) you saw that, **when all the vectors have norm 1, cosine** **distance, inner product and Euclidean distance rank the results in the same way**. That model returned normalised vectors, but not all models do, so check it with yours: compute the norm of a sample of the embeddings you already have in the database.

Checking it matters because, if the vectors are not normalised, each distance returns different chunks for the same query, and the operator stops being an implementation detail and becomes a decision that changes what your system retrieves. You would then have three problems:

1. Inner product favours the vectors with a larger norm even if they point in another direction, so a chunk may come out among the first because of the length of its vector and not because of its similarity to the question.
2. It would be enough to use one operator in the measurements of this lab and a different one in your function retrieve() or in the evaluation of lab 11 to be comparing results that are not comparable, with nothing to warn you.
3. An index built for one distance is of no use for queries that order by another, as you will see next. With normalised vectors, on the other hand, the three distances give the same order and the risk disappears.
3 / 9

-- page 3 --

In your project you will use cosine distance, which is the one of the baseline. A pgvector index is built for one specific distance, through its operator class, and it only serves the queries that order by the operator of that same distance (pgvector documentation, sections <u>HNSW</u> and <u>IVFFlat</u>). **Decide, therefore, which operator your queries use and with which operator** **class you will build the indexes, and write a paragraph that justifies it with the norm you** **have measured**.

**How to check it.** If the vectors are normalised, all the norms of the sample must be 1 except for a very small rounding error. If they are not, cosine distance and inner product no longer rank in the same way, and you have to bear it in mind every time you choose an operator.

**Voluntary experiment:** If your vectors are normalised, the pgvector documentation recommends inner product for performance (section <u>Exact Search</u>). You can check it by building the same index with the inner-product operator class, running the same queries with its operator and comparing two things: whether the 10 results match those of cosine distance, and whether the latency or the build time change. This experiment is not among the optional ones of the brief (Part 2, table 2), so it does not add points, but you may include it in the section on indexes of your report.

### 1.2. The sample of queries

To measure an index you need queries, and you do not have your golden set yet. **Use as** **queries a random sample of 200 chunks of your own corpus**, with the embedding that is already stored, distributed among your languages in the same proportion as the corpus and chosen with a fixed seed so that you can repeat it. Keep the identifiers of those chunks, because all the measurements of this lab are made with the same sample.

Bear in mind **two consequences** of this decision. The first is that each query is a chunk that is in the table, so the **first result will always be the chunk itself**, with a distance practically equal to zero, as in the self-retrieval test of lab 8 (section 4.1). The second is that **these vectors** **were computed with the passage convention of your model**, whereas real searches will arrive with the query convention and from short questions, so the sample is not distributed exactly like the queries your system will receive. In a real case you would measure with representative queries: at the very least, encoding those texts again with the query convention and, better still, with real questions from the users. To compare indexes with one another on the same corpus, the sample of chunks is a sufficient approximation, but explain this limitation in your report.

### 1.3. Exact search as the reference

The recall of an index is measured **against exact search**: for each query, the 10 nearest chunks according to exact search are the correct results, and the recall@10 of the index is the fraction of them that the index returns (lab 3, sections 4 and 7). **Compute now, with no index** **created, those 10 results for each of the 200 queries and store them**, because you will reuse them with all the indexes and with all the values of their parameters.

Measure also the latency of exact search with the methodology of lab 3: several passes over the sample, discarding the first one, and the median of the others. It is the number against which you will compare the indexes, and the one that will decide whether an index is worth having at your scale.

**Do not confuse the two recalls.** The recall@10 of this lab compares an index with exact search, and it only says how much is lost by searching approximately. The recall@10 you will measure in lab 11 compares what your system retrieves with your relevance judgments, 4 / 9

-- page 4 --

and it says whether it retrieves the documents that answer the question. An index with recall

<u>1.0 can return chunks that answer nothing.</u>
## 2. Indexes on your corpus

In this section you build an IVFFlat index and an HNSW index on your full corpus, you measure them with the sample and the reference results of section 1, and you decide with your numbers. It is the mandatory experiment on indexes of the project (brief, Part 2, section 3.1).

**START WITH WHAT TAKES LONGEST.** Building an index on your full corpus can take from less than a minute to a good part of the session, depending on the number of chunks, the dimension of your vectors and your computer, and the HNSW index is the slowest to build (lab 4, sections 2 and 3). Launch its build as soon as you finish section 1, and move on with IVFFlat in another session of the database while it finishes. **If your corpus is very large (for example, more than 100,000 chunks)**, expect it to take considerably longer than that of your classmates, and expect that the memory notice of section 2.2 may appear. **Do not measure on a part of the corpus to go faster:** the indexes are built and measured on the full corpus (brief, Part 2, section 1).

For each index you have to write down the same four measurements as in labs 3 and 4: the build time, the size of the index, the median latency over the sample and the recall@10 against exact search.

### 2.1. IVFFlat

The parameter lists depends on the number of rows of the table, so the value you used in lab 3 is not valid for your corpus. Compute it again for your number of rows with the rule given by the pgvector documentation (section <u>IVFFlat</u>). You have to look that rule up in the documentation and apply it, not choose a value by eye, and in your report you must state which rule you used and with how many rows. Build the index now that the table has all the data, because the lists are computed from the vectors present (lab 8, section 2.2).

Then measure the recall@10 and the latency for several values of probes, starting from the initial value recommended by the same documentation (the square root of lists) and going up until you reach a recall@10 of at least 0.95, which is the target at which you will compare the two indexes (lab 4, section 6). Check with <u>EXPLAIN</u> that each measurement really uses the index, because with high values of probes PostgreSQL may decide not to use it, and you would be measuring exact search again.

### 2.2. HNSW

Build the HNSW index with the default values of m and ef_construction (16 and 64, respectively), as in lab 4 (pgvector documentation, section <u>HNSW</u>). Studying the effect of those two parameters is one of the optional experiments (brief, Part 2, table 2), and it is not part of this lab.

The build is much faster when the graph fits in the memory that PostgreSQL reserves for these operations, which is set by the parameter maintenance_work_mem (pgvector documentation, section <u>Index Build Time</u>; PostgreSQL 17 documentation, section 19.4, <u>Resource Consumption</u>). Find out which value it has in your container and raise it before building, without going above the 2 GB of shared memory (--shm-size) with which you 5 / 9

-- page 5 --

created the container in lab 1, because the parallel build of HNSW uses that memory (lab 4, section 3). If during the build the notice “hnsw graph no longer fits into maintenance_work_mem” appears, it is not an error: the index will be built all the same, but it will take considerably longer. Write down whether it appeared and after how many rows, because it is a fact about your scale that must appear in your report.

Then measure the recall@10 and the latency for several values of ef_search (its default value is 40), until you reach the same target of 0.95 (lab 4, sections 4 and 5).

### 2.3. Comparison at the same recall

Comparing the latency of two indexes only makes sense if both return results of the same quality, as you saw in lab 4 (section 6). From each index, keep the lowest value of probes or of ef_search that reaches a recall@10 of 0.95, and gather the measurements in a table like table 2, with exact search in the first row. If one of the indexes does not reach 0.95 with any reasonable value, say so and give the maximum it reaches.

<u>Table 2. Measurements you have to gather.</u>

|Search|Build parameters|Build time|Size|Query parameter|Median latency|Recall@10|
|---|---|---|---|---|---|---|
|Exact IVFFlat HNSW|— lists = m = 16, ef_construction = 64|—|—|— probes = ef_search =||1.00|

Keep also the measurements of all the values you have tried, and not only those of the table, because the complete tables go in the appendix of your report (brief, Part 2, section 4).

### 2.4. Your decision

Answer with your numbers the question of the brief: would you use an index at your scale? Which one, and why? (brief, Part 2, section 3.1). There is no answer that is correct for everyone, and “I would not use any” is a valid answer if your measurements support it. Take into account, besides the latency, what each index costs: the build time, the space it takes, and that you will have to build it again when you ingest the corpus again with the alternative chunking of lab 12. Think also about what would change in your answer if the corpus were ten times larger.

Leave built the index you have chosen, if you have chosen one, because you will use it in section 3.

**From now on, check which search you are running.** With an index created, PostgreSQL may use it without telling you in any query that orders by distance. The baseline you will evaluate in lab 11 uses exact search, so you have to know how to force it even if the index exists, and to show that you have done so. **In the final submission you will be asked for the output of EXPLAIN showing that the** **baseline was evaluated with exact search**, that is, that the plan of the query does not use the index on the embeddings. We recommend that your own evaluation program runs EXPLAIN on the query, in the same session and with the same settings, and stores its output, because an EXPLAIN run by hand only shows the plan of that query at that moment. Find out <u>how to force exact search in the pgvector documentation.</u>

6 / 9

-- page 6 --

## 3. At home: your retrieve() and your answer()

This section is work for home. In it you adapt to your corpus the two functions you wrote in labs 6 and 7, and it is the basis of criterion 4 of the rubric (brief, Part 2, section 5). Do not leave it for the end, because the following labs rely on these two functions.

### 3.1. The full-text column for your languages

Full-text search does not compare the text as it is, but a normalised version of it, because otherwise “films” would not match “film”. That normalisation is done by the function to_tsvector, which discards the stop words and reduces each word to its stem (stemming) according to the rules of a text search configuration, which is different for each language (PostgreSQL 17 documentation, section 12.3.1, <u>Parsing Documents</u>). That is why each chunk must be processed with the configuration of its language, and the query with the same configuration as the chunks it searches among (lab 6, sections 3.3 and 3.4).

If you did not create the generated tsvector column in lab 8, add it now to your chunks

table (lab 8, section 2.2; PostgreSQL 17 documentation, section 5.4, <u>Generated Columns</u>, and

<u>ALTER TABLE</u>) and create its GIN index, as in lab 6 (section 3.3). Update your file schema.sql so that it still leaves the database ready from scratch.

**How to check it.** Look at the content of the column in several chunks of each language: the stop words of that language must not appear, and the words must be reduced to their stem. Then search for a word in the singular and check that it finds chunks that contain it in the plural.

### 3.2. The three modes

Your function retrieve() must offer the three modes of lab 6: vector search, full-text search, and hybrid search with RRF fusion in a single SQL query (lab 6, sections 1.2, 4.3 and

4.4). Adapt it to your tables and bear in mind these requirements:
- The question is encoded with the query convention of your model (lab 8, section 2.1).
- Vector search must be able to run in both ways, with exact search and with your index, and the function must let you choose which, because the baseline of lab 11 uses exact search (section 2.4).
- The values of the question and of the filters are passed to the query as parameters, never by building the text of the SQL query from them (psycopg 3 documentation, <u>Passing</u> <u>parameters to SQL queries</u>).
- Each result must include the stable identifier of its document (lab 8, section 1.2), because in your project relevance is judged by document (brief, Part 2, section 2). **How to check it.** Run the same question in the three modes and read the results: the three must return chunks related to the question, and each result of hybrid search must be among the candidates of at least one of the other two searches, because RRF fusion only reorders what they return (lab 6, sections 4.2 and 4.3). Try also a question written in one language whose answer is in documents of another, and observe which mode solves it and which does not (lab 6, section 3.5).
### 3.3. Filters and the silent failure of HNSW

The filters on your metadata must work in the three modes. Use the ones you prepared in lab 8 (section 1.3), with the selectivity you computed on the chunks, and remember that in

7 / 9

-- page 7 --

hybrid search the filter is applied in both branches of the query, because otherwise one of them may bring in chunks that do not satisfy it (lab 6, section 4.3).

In lab 6 (section 2.4) you saw that, when an approximate index is combined with a filter, the query may return fewer than *k* results even though there are *k* or more chunks that satisfy the condition, and without giving any error (pgvector documentation, section <u>Filtering</u>). All of you have to check whether it happens to you: run with your index a query with your most selective filter, count how many results it returns and, if they are fewer than *k*, apply one of the remedies you saw in that lab and check that it solves the problem. One documented case is enough, with the filter, the number of results before and after, and the remedy you applied. If in section 2.4 you decided not to use any index, or you chose IVFFlat, do this check all the same with the HNSW index you built in section 2.2, because it is the one the rubric values (brief, Part 2, section 5, criterion 4).

Studying it systematically, with filters of different selectivities and comparing several remedies and their cost in latency, is the optional experiment “Filters” (brief, Part 2, table 2). Bear in mind that this failure only affects the searches that use the index, so it does not change the metrics of your baseline, which is evaluated with exact search.

### 3.4. Your answer()

Adapt your pipeline of lab 7 so that it answers with your retrieve() on your corpus (lab 7, sections 3.2 and 3.3). The source that is cited is the “document” of your corpus (lab 7, section

2.2; brief, Part 1, section 2.2), and the citations must be checkable against the identifiers of your database. Try it with the five questions of your proposal. **If you want to use an external LLM.** In lab 7 (section 1.4) you saw that your function generate() works with any provider that accepts the same format, changing only the URL, the model and the key. You may use an external API in your project, and how to do it you have to find out yourselves in the documentation of the provider you choose, but under these conditions:
**1.** Only to generate the answers. The embeddings are always computed on your computer with your model.
**2.** It is voluntary and it does not raise the grade. The project must be completable entirely with Ollama.
**3.** The key must not appear in your code, in Git or in the files you submit.
**4.** The texts of your corpus leave your computer: check that its licence allows it.
**5.** In your report you must state the provider, the exact model and the dates on which you used it, and explain how you did it.
**6.** The code you submit must still work with Ollama by changing only the configuration, so <u>that it can be checked without your key.</u>
## 4. Common mistakes

<u>Table 3. Common mistakes in this lab.</u>

|Mistake|What happens|Where it is explained|
|---|---|---|
|Measuring on a part of the corpus to go faster|The measurements do not correspond to your scale, and the decision is not valid|Section 2|
|Changing the sample of queries between one index and another|The measurements are not comparable|Section 1.2|
||8 / 9||

-- page 8 --

|Mistake|What happens|Where it is explained|
|---|---|---|
|Confusing the recall of the index with that of the retrieval|An index with high recall is taken for a system that retrieves well|Section 1.3|
|Querying with a distance operator different from that of the operator class of the index|There is no error, but the index is not used|Section 1.1|
|Copying the value of lists from lab 3, or choosing it by eye|The index is badly sized for your number of rows|Section 2.1|
|Raising probes until PostgreSQL stops using the index|Exact search is measured in the belief that the index is being measured|Section 2.1|
|Ignoring the notice about maintenance_work_mem, or raising it above 2 GB|The HNSW build takes much longer, or fails|Section 2.2; lab 4, section 3|
|Comparing the latency of two indexes at different recall|The index that returns worse results wins|Section 2.3; lab 4, section 6|
|Taking for granted that a query runs exact search when an index exists|The baseline stops being exact with nothing to warn you|Section 2.4|
|Using the same text search configuration for all the languages, or a different one in the query|There is no error, but full-text search finds less in some language|Section 3.1|
|Building the SQL query by concatenating the values|Errors with quotation marks, and risk of SQL injection|Section 3.2|
|Applying the filter in only one branch of hybrid search|Results that do not satisfy the filter appear|Section 3.3; lab 6, section 4.3|
|Not counting the results of a query with index and filter|Fewer than k results are returned without any error|Section 3.3; lab 6, section 2.4|

## Lab deliverable

Submit it on Ágora at the latest on **Tuesday 1 December at 23:59**. It will **NOT** have a grade, but it lets the instructor follow how each project is progressing and warn you in time if something is not going well, so submit what you have, even if it is not final, in a single compressed file (.zip) with:

- the check of the norm of your vectors and the paragraph on the operator and the operator class (section 1.1);
- table 2 with your measurements (section 2.3) and your reasoned decision (section 2.4);
- the output of EXPLAIN of a query with exact search forced and of another one that uses your index (section 2.4);
- the output of the same question in the three modes and that of a question with a filter, as you have them at that moment (sections 3.2 and 3.3);
- your file schema.sql, if it has changed since lab 8.
9 / 9

-- page 9 --
