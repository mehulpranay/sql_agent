"""
exemplars.py  --  the two few-shot examples shown to the agent before every question (v2 format).

    exemplar_1 : academic DB (empty tables), converted mechanically by make_exemplars.py
    exemplar_2 : activity_1, a real zero-shot run on the v2 schema, produced by make_exemplars.py
"""

exemplar_1 = [{'role': 'user',
  'content': 'Database Schema:\n'
             'Tables: author, conference, domain, domain_author, domain_conference, journal, domain_journal, '
             'keyword, domain_keyword, publication, domain_publication, organization, publication_keyword, '
             'writes, cite\n'
             'ForeignKeys:\n'
             'domain_author.aid (0 rows / 0 distinct) = author.aid (PK)\n'
             'domain_author.did (0 rows / 0 distinct) = domain.did (PK)\n'
             'domain_conference.cid (0 rows / 0 distinct) = conference.cid (PK)\n'
             'domain_conference.did (0 rows / 0 distinct) = domain.did (PK)\n'
             'domain_journal.did (0 rows / 0 distinct) = domain.did (PK)\n'
             'domain_journal.jid (0 rows / 0 distinct) = journal.jid (PK)\n'
             'domain_keyword.did (0 rows / 0 distinct) = domain.did (PK)\n'
             'domain_keyword.kid (0 rows / 0 distinct) = keyword.kid (PK)\n'
             'publication.cid (0 rows / 0 distinct) = conference.cid (PK)\n'
             'publication.jid (0 rows / 0 distinct) = journal.jid (PK)\n'
             'domain_publication.did (0 rows / 0 distinct) = domain.did (PK)\n'
             'domain_publication.pid (0 rows / 0 distinct) = publication.pid (PK)\n'
             'publication_keyword.pid (0 rows / 0 distinct) = publication.pid (PK)\n'
             'publication_keyword.kid (0 rows / 0 distinct) = keyword.kid (PK)\n'
             'writes.aid (0 rows / 0 distinct) = author.aid (PK)\n'
             'writes.pid (0 rows / 0 distinct) = publication.pid (PK)\n'
             'cite.cited (0 rows / 0 distinct) = publication.pid (PK)\n'
             'cite.citing (0 rows / 0 distinct) = publication.pid (PK)\n'
             '\n'
             "Question: Return me the author in the 'University of Michigan' in Databases area whose papers "
             'have more than 5000 total citations.'},
 {'role': 'assistant',
  'content': 'Thought: This database has no data, so SearchValue would return empty results. I will proceed '
             'directly to finding relevant columns for: author name, university name, academic domain, and '
             'total citations.',
  'tool_calls': [{'id': 'call_001',
                  'type': 'function',
                  'function': {'name': 'search_column',
                               'arguments': '{"query": ["author name", "university name", "academic domain", '
                                            '"total citations"]}'}}]},
 {'role': 'tool',
  'content': "{'author name': [{'column': 'name', 'format': 'text', 'table': 'author', 'statistics': 'e.g: "
             "[]', 'profile': '0 rows, 0 distinct'}, {'column': 'name', 'format': 'text', 'table': "
             "'journal', 'statistics': 'e.g: []', 'profile': '0 rows, 0 distinct'}, {'column': 'name', "
             "'format': 'text', 'table': 'conference', 'statistics': 'e.g: []', 'profile': '0 rows, 0 "
             "distinct'}, {'column': 'name', 'format': 'text', 'table': 'keyword', 'statistics': 'e.g: []', "
             "'profile': '0 rows, 0 distinct'}, {'column': 'name', 'format': 'text', 'table': "
             "'organization', 'statistics': 'e.g: []', 'profile': '0 rows, 0 distinct'}], 'university name': "
             "[{'column': 'name', 'format': 'text', 'table': 'journal', 'statistics': 'e.g: []', 'profile': "
             "'0 rows, 0 distinct'}, {'column': 'name', 'format': 'text', 'table': 'conference', "
             "'statistics': 'e.g: []', 'profile': '0 rows, 0 distinct'}, {'column': 'name', 'format': "
             "'text', 'table': 'author', 'statistics': 'e.g: []', 'profile': '0 rows, 0 distinct'}, "
             "{'column': 'homepage', 'format': 'text', 'table': 'organization', 'statistics': 'e.g: []', "
             "'profile': '0 rows, 0 distinct'}, {'column': 'name', 'format': 'text', 'table': "
             "'organization', 'statistics': 'e.g: []', 'profile': '0 rows, 0 distinct'}], 'academic domain': "
             "[{'column': 'did', 'format': 'number', 'table': 'domain_author', 'statistics': 'e.g: []', "
             "'profile': '0 rows, 0 distinct'}, {'column': 'did', 'format': 'number', 'table': "
             "'domain_journal', 'statistics': 'e.g: []', 'profile': '0 rows, 0 distinct'}, {'column': 'did', "
             "'format': 'number', 'table': 'domain_conference', 'statistics': 'e.g: []', 'profile': '0 rows, "
             "0 distinct'}, {'column': 'name', 'format': 'text', 'table': 'domain', 'statistics': 'e.g: []', "
             "'profile': '0 rows, 0 distinct'}, {'column': 'did', 'format': 'number', 'table': "
             "'domain_keyword', 'statistics': 'e.g: []', 'profile': '0 rows, 0 distinct'}], 'total "
             "citations': [{'column': 'cited', 'format': 'number', 'table': 'cite', 'statistics': 'e.g: []', "
             "'profile': '0 rows, 0 distinct'}, {'column': 'citation_num', 'format': 'number', 'table': "
             "'publication', 'statistics': 'e.g: []', 'profile': '0 rows, 0 distinct'}, {'column': 'citing', "
             "'format': 'number', 'table': 'cite', 'statistics': 'e.g: []', 'profile': '0 rows, 0 "
             "distinct'}]}",
  'tool_call_id': 'call_001'},
 {'role': 'assistant',
  'content': 'Thought: author.name, domain.name, and publication.citation_num are relevant. However '
             'university name was not found correctly — results show journal, conference, and author names '
             'but not a university/organization name column. A university is a type of organization, so I '
             'should search for organization name specifically.',
  'tool_calls': [{'id': 'call_002',
                  'type': 'function',
                  'function': {'name': 'search_column', 'arguments': '{"query": ["organization name"]}'}}]},
 {'role': 'tool',
  'content': "[{'column': 'name', 'format': 'text', 'table': 'organization', 'statistics': 'e.g: []'}, "
             "{'column': 'homepage', 'format': 'text', 'table': 'organization', 'statistics': 'e.g: []'}, "
             "{'column': 'name', 'format': 'text', 'table': 'journal', 'statistics': 'e.g: []'}, {'column': "
             "'name', 'format': 'text', 'table': 'conference', 'statistics': 'e.g: []'}, {'column': 'name', "
             "'format': 'text', 'table': 'domain', 'statistics': 'e.g: []'}]",
  'tool_call_id': 'call_002'},
 {'role': 'assistant',
  'content': 'Thought: organization.name is the university name column. Columns to select: author.name. '
             'Columns to filter: domain.name, organization.name, publication.citation_num. I need join paths '
             'between these.',
  'tool_calls': [{'id': 'call_003',
                  'type': 'function',
                  'function': {'name': 'FindShortestPath',
                               'arguments': '{"start": ["author.name"], "end": ["domain.name", '
                                            '"organization.name", "publication.citation_num"]}'}}]},
 {'role': 'tool',
  'content': "[('author.name', 'domain.name', 'author.name <-> author.aid = domain_author.aid <-> "
             "domain_author.did = domain.did <-> domain.name'), ('author.name', 'organization.name', "
             "'author.name <-> author.oid = organization.oid <-> organization.name'), ('author.name', "
             "'publication.citation_num', 'author.name <-> author.aid = writes.aid <-> writes.pid = "
             "publication.pid <-> publication.citation_num')]",
  'tool_call_id': 'call_003'},
 {'role': 'assistant',
  'content': 'Thought: I have all join paths. The question asks for authors with more than 5000 total '
             'citations — this requires GROUP BY author.name with HAVING SUM(citation_num) > 5000.',
  'tool_calls': [{'id': 'call_004',
                  'type': 'function',
                  'function': {'name': 'ExecuteSQL',
                               'arguments': '{"sql": "SELECT author.name FROM author JOIN domain_author ON '
                                            'author.aid = domain_author.aid JOIN domain ON domain_author.did '
                                            '= domain.did JOIN organization ON author.oid = organization.oid '
                                            'JOIN writes ON author.aid = writes.aid JOIN publication ON '
                                            "writes.pid = publication.pid WHERE domain.name = 'Databases' "
                                            "AND organization.name = 'University of Michigan' GROUP BY "
                                            'author.name HAVING SUM(publication.citation_num) > 5000"}'}}]},
 {'role': 'tool', 'content': '[]', 'tool_call_id': 'call_004'},
 {'role': 'assistant',
  'content': 'Thought: The query returned empty results — this is expected as the database tables are empty. '
             'The SQL structure is correct and complete.',
  'tool_calls': [{'id': 'call_005', 'type': 'function', 'function': {'name': 'Done', 'arguments': '{}'}}]},
 {'role': 'tool', 'content': 'Task Complete', 'tool_call_id': 'call_005'}]

exemplar_2 = [{'role': 'user',
  'content': 'Database Schema:\n'
             'Tables: Activity, Participates_in, Faculty_Participates_in, Student, Faculty\n'
             'ForeignKeys:\n'
             'Participates_in.stuid (70 rows / 30 distinct) = Student.StuID (PK)\n'
             'Participates_in.actid (70 rows / 13 distinct) = Activity.actid (PK)\n'
             'Faculty_Participates_in.FacID (40 rows / 18 distinct) = Faculty.FacID (PK)\n'
             'Faculty_Participates_in.actid (40 rows / 13 distinct) = Activity.actid (PK)\n'
             '\n'
             'Question: Which female students and male professors participated in the Soccer activity? List '
             'their names.'},
 {'role': 'assistant',
  'content': "Thought: I'll analyze the schema to find the relevant columns for this question.",
  'tool_calls': [{'id': 'call_001',
                  'type': 'function',
                  'function': {'name': 'search_column',
                               'arguments': '{"query": ["student name", "student gender", "faculty name", '
                                            '"faculty gender", "activity name"]}'}}]},
 {'role': 'tool',
  'content': "{'student name': [{'column': 'Major', 'format': 'number', 'table': 'Student', 'statistics': "
             "'e.g: [600, 520, 540]', 'profile': '34 rows, 6 distinct'}, {'column': 'LName', 'format': "
             '\'text\', \'table\': \'Student\', \'statistics\': "e.g: [\'Smith\', \'Kim\', \'Jones\']", '
             "'profile': '34 rows, 31 distinct'}, {'column': 'Fname', 'format': 'text', 'table': 'Student', "
             '\'statistics\': "e.g: [\'Linda\', \'Tracy\', \'Shiela\']", \'profile\': \'34 rows, 24 '
             "distinct'}, {'column': 'Advisor', 'format': 'number', 'table': 'Student', 'statistics': 'e.g: "
             "[1121, 7712, 7792]', 'profile': '34 rows, 18 distinct'}, {'column': 'Sex', 'format': 'text', "
             '\'table\': \'Student\', \'statistics\': "e.g: [\'F\', \'M\']", \'profile\': \'34 rows, 2 '
             "distinct'}], 'student gender': [{'column': 'Sex', 'format': 'text', 'table': 'Student', "
             '\'statistics\': "e.g: [\'F\', \'M\']", \'profile\': \'34 rows, 2 distinct\'}, {\'column\': '
             '\'Sex\', \'format\': \'text\', \'table\': \'Faculty\', \'statistics\': "e.g: [\'M\', \'F\']", '
             "'profile': '58 rows, 2 distinct'}, {'column': 'Major', 'format': 'number', 'table': 'Student', "
             "'statistics': 'e.g: [600, 520, 540]', 'profile': '34 rows, 6 distinct'}, {'column': 'Age', "
             "'format': 'number', 'table': 'Student', 'statistics': 'e.g: [18, 19, 21]', 'profile': '34 "
             "rows, 9 distinct'}, {'column': 'FacID', 'format': 'number', 'table': 'Faculty', 'statistics': "
             "'e.g: [1082, 1121, 1148]', 'profile': 'PK, 58 rows'}], 'faculty name': [{'column': 'Fname', "
             '\'format\': \'text\', \'table\': \'Faculty\', \'statistics\': "e.g: [\'Mark\', \'Michael\', '
             '\'Gerald\']", \'profile\': \'58 rows, 53 distinct\'}, {\'column\': \'Rank\', \'format\': '
             '\'text\', \'table\': \'Faculty\', \'statistics\': "e.g: [\'Instructor\', \'Professor\', '
             '\'AssocProf\']", \'profile\': \'58 rows, 4 distinct\'}, {\'column\': \'Lname\', \'format\': '
             '\'text\', \'table\': \'Faculty\', \'statistics\': "e.g: [\'Giuliano\', \'Goodrich\', '
             '\'Masson\']", \'profile\': \'no repeats, 58 rows\'}, {\'column\': \'FacID\', \'format\': '
             "'number', 'table': 'Faculty', 'statistics': 'e.g: [1082, 1121, 1148]', 'profile': 'PK, 58 "
             "rows'}, {'column': 'FacID', 'format': 'number', 'table': 'Faculty_Participates_in', "
             "'statistics': 'e.g: [1082, 1121, 1193]', 'profile': '40 rows, 18 distinct'}], 'faculty "
             "gender': [{'column': 'Sex', 'format': 'text', 'table': 'Faculty', 'statistics': "
             '"e.g: [\'M\', \'F\']", \'profile\': \'58 rows, 2 distinct\'}, {\'column\': \'Rank\', '
             '\'format\': \'text\', \'table\': \'Faculty\', \'statistics\': "e.g: [\'Instructor\', '
             '\'Professor\', \'AssocProf\']", \'profile\': \'58 rows, 4 distinct\'}, {\'column\': \'FacID\', '
             "'format': 'number', 'table': 'Faculty', 'statistics': 'e.g: [1082, 1121, 1148]', 'profile': "
             "'PK, 58 rows'}, {'column': 'FacID', 'format': 'number', 'table': 'Faculty_Participates_in', "
             "'statistics': 'e.g: [1082, 1121, 1193]', 'profile': '40 rows, 18 distinct'}, {'column': "
             '\'Fname\', \'format\': \'text\', \'table\': \'Faculty\', \'statistics\': "e.g: [\'Mark\', '
             '\'Michael\', \'Gerald\']", \'profile\': \'58 rows, 53 distinct\'}], \'activity name\': '
             "[{'column': 'activity_name', 'format': 'text', 'table': 'Activity', 'statistics': "
             '"e.g: [\'Mountain Climbing\', \'Canoeing\', \'Kayaking\']", \'profile\': \'no repeats, 16 '
             "rows'}, {'column': 'actid', 'format': 'number', 'table': 'Activity', 'statistics': 'e.g: [770, "
             "771, 772]', 'profile': 'PK, 16 rows'}, {'column': 'actid', 'format': 'number', 'table': "
             "'Participates_in', 'statistics': 'e.g: [770, 771, 777]', 'profile': '70 rows, 13 distinct'}, "
             "{'column': 'actid', 'format': 'number', 'table': 'Faculty_Participates_in', 'statistics': "
             "'e.g: [784, 785, 790]', 'profile': '40 rows, 13 distinct'}, {'column': 'Lname', 'format': "
             '\'text\', \'table\': \'Faculty\', \'statistics\': "e.g: [\'Giuliano\', \'Goodrich\', '
             '\'Masson\']", \'profile\': \'no repeats, 58 rows\'}]}',
  'tool_call_id': 'call_001'},
 {'role': 'assistant',
  'content': 'Thought: Let me verify the Soccer activity value and check the Rank values for professors.',
  'tool_calls': [{'id': 'call_002',
                  'type': 'function',
                  'function': {'name': 'search_value',
                               'arguments': '{"query": "Soccer", "table": "Activity", "column": '
                                            '"activity_name"}'}}]},
 {'role': 'tool',
  'content': "[{'contents': 'Soccer', 'table': 'Activity', 'column': 'activity_name'}]",
  'tool_call_id': 'call_002'},
 {'role': 'assistant',
  'content': "Thought: Now let me verify the value 'Professor' in Faculty.Rank.",
  'tool_calls': [{'id': 'call_003',
                  'type': 'function',
                  'function': {'name': 'search_value',
                               'arguments': '{"column": "Rank", "query": "Professor", "table": '
                                            '"Faculty"}'}}]},
 {'role': 'tool',
  'content': "[{'contents': 'Professor', 'table': 'Faculty', 'column': 'Rank'}]",
  'tool_call_id': 'call_003'},
 {'role': 'assistant',
  'content': 'Thought: Now let me find the join paths between the relevant tables.',
  'tool_calls': [{'id': 'call_004',
                  'type': 'function',
                  'function': {'name': 'FindShortestPath',
                               'arguments': '{"start": ["Student.StuID", "Faculty.FacID"], "end": '
                                            '["Activity.actid"]}'}}]},
 {'role': 'tool',
  'content': "[('Student.StuID', 'Activity.actid', 'Student.StuID = Participates_in.stuid <-> "
             "Participates_in.actid = Activity.actid'), ('Faculty.FacID', 'Activity.actid', 'Faculty.FacID = "
             "Faculty_Participates_in.FacID <-> Faculty_Participates_in.actid = Activity.actid')]",
  'tool_call_id': 'call_004'},
 {'role': 'assistant',
  'content': "Thought: I have all the information needed. I'll use a UNION to combine female students and "
             'male professors who participated in Soccer.',
  'tool_calls': [{'id': 'call_005',
                  'type': 'function',
                  'function': {'name': 'ExecuteSQL',
                               'arguments': '{"sql": "SELECT s.Fname, s.LName\\nFROM Student s\\nJOIN '
                                            'Participates_in p ON s.StuID = p.stuid\\nJOIN Activity a ON '
                                            "p.actid = a.actid\\nWHERE a.activity_name = 'Soccer' AND s.Sex "
                                            "= 'F'\\nUNION\\nSELECT f.Fname, f.Lname\\nFROM Faculty f\\nJOIN "
                                            'Faculty_Participates_in fp ON f.FacID = fp.FacID\\nJOIN '
                                            'Activity a ON fp.actid = a.actid\\nWHERE a.activity_name = '
                                            '\'Soccer\' AND f.Sex = \'M\' AND f.Rank = \'Professor\';"}'}}]},
 {'role': 'tool',
  'content': "[('Linda', 'Smith'), ('Michael', 'Goodrich'), ('Sarah', 'Schmidt'), ('Stacy', 'Prater')]",
  'tool_call_id': 'call_005'},
 {'role': 'assistant',
  'content': 'Thought: The query returned the female students and male professors who participated in '
             'Soccer:\n'
             '\n'
             '- Linda Smith (female student)\n'
             '- Sarah Schmidt (female student)\n'
             '- Stacy Prater (female student)\n'
             '- Michael Goodrich (male professor)',
  'tool_calls': [{'id': 'call_006', 'type': 'function', 'function': {'name': 'Done', 'arguments': '{}'}}]},
 {'role': 'tool', 'content': 'Task Complete', 'tool_call_id': 'call_006'}]
