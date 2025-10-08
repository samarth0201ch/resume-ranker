"""LLM prompt templates for resume entity extraction and scoring."""


ENTITY_EXTRACTION_PROMPT ="""
You are an expert resume parser. Extract structured information from the following resume text.

Resume Text:
{resume_text}

Extract the following entities and return them in valid JSON format:
- name: Full name of the candidate
- email: Email address
- phone: Phone number
- summary: Professional summary or objective (if present)
- skills: List of technical and soft skills
- experience: List of work experience entries, each with:
  - title: Job title
  - company: Company name
  - duration: Time period worked (e.g., "2020-Present", "Jan 2018 - Dec 2020")
  - description: Brief description of responsibilities (optional)
- education: List of education entries, each with:
  - degree: Degree earned
  - institution: School/University name
  - year: Graduation year or time period (optional)

Return ONLY valid JSON. If a field cannot be found, use null or an empty list as appropriate.

Example format:
{{
  "name": "John Doe",
  "email": "john@example.com",
  "phone": "+1-234-567-8900",
  "summary": "Experienced software engineer...",
  "skills": ["Python", "FastAPI", "MongoDB"],
  "experience": [
    {{
      "title": "Senior Developer",
      "company": "Tech Corp",
      "duration": "2020-Present",
      "description": "Led backend development..."
    }}
  ],
  "education": [
    {{
      "degree": "Bachelor of Science in Computer Science",
      "institution": "University Name",
      "year": "2019"
    }}
  ]
}}
"""


SCORING_PROMPT = """
You are an expert technical recruiter with years of experience in matching candidates to job requirements.

Job Description:
{job_description}

Candidate's Resume Entities:
{resume_entities}

Your task:
1. Analyze how well the candidate matches the job requirements
2. Assign a suitability score from 1 (poor match) to 10 (perfect match)
3. Provide a clear, concise justification for your score

Scoring Guidelines:
- 9-10: Exceptional match - meets or exceeds all key requirements
- 7-8: Strong match - meets most key requirements with minor gaps
- 5-6: Moderate match - meets some requirements but has notable gaps
- 3-4: Weak match - significant gaps in key requirements
- 1-2: Poor match - does not meet most requirements

Return your response in valid JSON format:
{{
  "score": 8,
  "justification": "- Strong alignment with required skills (Python, FastAPI, MongoDB)\\n- 3+ years of relevant experience matches senior role requirements\\n- Proven leadership experience aligns with team lead expectations\\n- Lacks experience with GraphQL mentioned as 'nice to have'\\n- No certifications listed, though not required"
}}

Focus on:
- Technical skills match
- Experience level and relevance
- Educational background alignment
- Any standout strengths or red flags

Be objective, specific, and actionable in your justification. Use bullet points for clarity.
"""