-- 05_neon_role_taxonomy_remediation.sql
-- Selective role-only Neon synchronization for SSKS Role Taxonomy & Alias Remediation.
-- Scope: ONLY ssks.roles (read/lock), ssks.role_aliases (32 UPDATE, 21 DELETE, 10 INSERT),
--        ssks.role_domains (1 INSERT), and ssks.role_external_ids (read-only verification).
-- Does NOT touch skills, skill_aliases, skill_domains, skill_external_ids, knowledge_sources,
-- candidates, embeddings, or any other schema/table.

BEGIN;

LOCK TABLE
    ssks.roles,
    ssks.role_aliases,
    ssks.role_domains
IN SHARE ROW EXCLUSIVE MODE;

-- Guard 1: Precondition checks against live Neon state.
DO $$
DECLARE
    v_cnt integer;
    v_expected integer;
BEGIN
    IF NOT EXISTS (SELECT 1 FROM information_schema.schemata WHERE schema_name = 'ssks') THEN
        RAISE EXCEPTION 'Aborting sync: schema ssks does not exist';
    END IF;

    SELECT count(*) INTO v_cnt FROM ssks.roles;
    IF v_cnt <> 94 THEN
        RAISE EXCEPTION 'Aborting sync: expected 94 rows in ssks.roles, found %', v_cnt;
    END IF;

    SELECT count(*) INTO v_cnt FROM ssks.role_aliases;
    IF v_cnt <> 897 THEN
        RAISE EXCEPTION 'Aborting sync: expected 897 pre-sync rows in ssks.role_aliases, found %', v_cnt;
    END IF;

    SELECT count(*) INTO v_cnt FROM ssks.role_domains;
    IF v_cnt <> 93 THEN
        RAISE EXCEPTION 'Aborting sync: expected 93 pre-sync rows in ssks.role_domains, found %', v_cnt;
    END IF;

    SELECT count(*) INTO v_cnt FROM ssks.role_external_ids;
    IF v_cnt <> 35 THEN
        RAISE EXCEPTION 'Aborting sync: expected 35 rows in ssks.role_external_ids, found %', v_cnt;
    END IF;

    SELECT count(*) INTO v_cnt
    FROM ssks.knowledge_sources
    WHERE source_id = 'c77d3f89-c870-552e-8dc4-186309a1b203'::uuid AND source_code = 'SSKS_CURATION';
    IF v_cnt <> 1 THEN
        RAISE EXCEPTION 'Aborting sync: missing SSKS_CURATION knowledge source';
    END IF;

    IF EXISTS (SELECT 1 FROM ssks.role_domains WHERE role_id = 'RL-000094' AND domain_id = 'DOM-IT') THEN
        RAISE EXCEPTION 'Aborting sync: (RL-000094, DOM-IT) already exists in ssks.role_domains';
    END IF;

    -- Verify all required target canonical roles exist and are ACTIVE.
    WITH req_roles(role_id) AS (
        VALUES
        ('RL-000005'), ('RL-000008'), ('RL-000028'), ('RL-000031'), ('RL-000036'),
        ('RL-000037'), ('RL-000038'), ('RL-000039'), ('RL-000040'), ('RL-000044'),
        ('RL-000045'), ('RL-000046'), ('RL-000047'), ('RL-000048'), ('RL-000051'),
        ('RL-000052'), ('RL-000070'), ('RL-000075'), ('RL-000082'), ('RL-000094')
    )
    SELECT count(*) INTO v_cnt
    FROM ssks.roles r
    JOIN req_roles req ON req.role_id = r.role_id
    WHERE r.status = 'ACTIVE';
    IF v_cnt <> 20 THEN
        RAISE EXCEPTION 'Aborting sync: missing or inactive target canonical roles (found % of 20)', v_cnt;
    END IF;

    -- Verify all 32 reassignment aliases match expected pre-sync ownership and text.
    WITH expected_updates(alias_id, old_role_id, alias_text, normalized_alias, verification_status) AS (
        VALUES
        ('21a2d6ac-af20-5500-97a1-483bba6452c6'::uuid, 'RL-000032', 'Back End Developer', 'back end developer', 'VERIFIED'),
        ('1b74b9ff-d736-5456-bbd5-b3e4b16af858'::uuid, 'RL-000032', 'Back End Engineer', 'back end engineer', 'VERIFIED'),
        ('174c5c09-1138-5ded-bc49-b8d5aff3595e'::uuid, 'RL-000032', 'Back End Software Engineer', 'back end software engineer', 'VERIFIED'),
        ('84ba6945-d7f6-5ccb-bba3-d7e05d5e2b5d'::uuid, 'RL-000032', 'Front End Developer', 'front end developer', 'VERIFIED'),
        ('bfeb4045-8cd2-525c-9800-9d2a05b2d901'::uuid, 'RL-000032', 'Front End Engineer', 'front end engineer', 'VERIFIED'),
        ('9ef7a7c2-7d16-5add-8a33-5e7add123abc'::uuid, 'RL-000032', 'Front End React Developer', 'front end react developer', 'VERIFIED'),
        ('c3f874d0-5073-5c9a-8065-533439540f82'::uuid, 'RL-000032', 'Front End Software Engineer', 'front end software engineer', 'VERIFIED'),
        ('561390db-cb35-5f07-a2d0-4e1f6eb59094'::uuid, 'RL-000032', 'Front End Web Developer', 'front end web developer', 'VERIFIED'),
        ('09f6fe58-6092-5377-b5b0-f85cb15107a0'::uuid, 'RL-000030', 'Full Stack Engineer', 'full stack engineer', 'VERIFIED'),
        ('33970b98-73c8-5499-b2ec-35d47de4d09c'::uuid, 'RL-000030', 'Full Stack Software Engineer', 'full stack software engineer', 'VERIFIED'),
        ('72fe5ec8-420b-5aad-9d39-44ea77433284'::uuid, 'RL-000032', 'Full Stack Web Developer', 'full stack web developer', 'VERIFIED'),
        ('4f2e0a20-4fdb-5fb5-89ce-194f4400c342'::uuid, 'RL-000030', 'Embedded Software Engineer', 'embedded software engineer', 'VERIFIED'),
        ('a6d051b5-4dd2-58b7-a080-e54815847214'::uuid, 'RL-000030', 'Embedded Engineer', 'embedded engineer', 'VERIFIED'),
        ('02accd74-c8c6-59de-abd2-e62c98d21a6a'::uuid, 'RL-000028', 'Cybersecurity Engineer', 'cybersecurity engineer', 'VERIFIED'),
        ('5f71629b-30d8-56b3-a528-fa38ec8c93bc'::uuid, 'RL-000031', 'Test Automation Engineer', 'test automation engineer', 'VERIFIED'),
        ('6cbc16c5-3d14-5384-9d15-9ff1ee7037ec'::uuid, 'RL-000031', 'Automation Tester', 'automation tester', 'VERIFIED'),
        ('f0b048c7-b965-58dd-b897-61ec122edd6a'::uuid, 'RL-000031', 'Quality Assurance Automation Engineer (QA Automation Engineer)', 'quality assurance automation engineer (qa automation engineer)', 'VERIFIED'),
        ('58e7aa72-cf5e-555b-ad2d-28a0ad56477f'::uuid, 'RL-000030', 'Extract Transform Load Developer', 'extract transform load developer', 'VERIFIED'),
        ('7cbee865-b439-5319-89d7-6ed610d40b23'::uuid, 'RL-000030', 'Application Integration Engineer', 'application integration engineer', 'VERIFIED'),
        ('7b4fcd92-a314-572b-b65b-d77d4749ca82'::uuid, 'RL-000030', 'Mobile Device Developer', 'mobile device developer', 'VERIFIED'),
        ('8c4a4e82-1eec-5678-b508-7bf113a53a8f'::uuid, 'RL-000025', 'HRIS Analyst (Human Resources Information System Analyst)', 'hris analyst (human resources information system analyst)', 'VERIFIED'),
        ('a3015b90-3a22-51c7-9145-c3343d26278d'::uuid, 'RL-000030', 'DevOps Engineer (Development Operations Engineer)', 'devops engineer (development operations engineer)', 'VERIFIED'),
        ('d3364e94-3e47-55ab-962e-27c147f4355a'::uuid, 'RL-000030', 'DevOps Developer (Development and Operations Developer)', 'devops developer (development and operations developer)', 'VERIFIED'),
        ('a58ae0ad-213f-50c4-9a8c-48b8b916efdf'::uuid, 'RL-000029', 'AI Engineer (Artificial Intelligence Engineer)', 'ai engineer (artificial intelligence engineer)', 'VERIFIED'),
        ('24bb8888-e8cb-543c-8c15-1e38ddaab632'::uuid, 'RL-000029', 'Artificial Intelligence Specialist (AI Specialist)', 'artificial intelligence specialist (ai specialist)', 'VERIFIED'),
        ('7b287654-953f-5557-9285-bd482c65e53a'::uuid, 'RL-000030', 'AI Specialist (Artificial Intelligence Specialist)', 'ai specialist (artificial intelligence specialist)', 'VERIFIED'),
        ('ec4d3530-48e7-51fb-bcd1-ea77076aa85e'::uuid, 'RL-000029', 'NLP Engineer (Natural Language Processing Engineer)', 'nlp engineer (natural language processing engineer)', 'VERIFIED'),
        ('a047d32f-1056-5b57-bd2b-cfe38a4cf293'::uuid, 'RL-000030', 'Software Quality Engineer (SQE)', 'software quality engineer (sqe)', 'VERIFIED'),
        ('6bb38626-6d6c-51ea-97af-cb6364697523'::uuid, 'RL-000031', 'User Interface and User Experience Designer (UI/UX Designer)', 'user interface and user experience designer (ui/ux designer)', 'VERIFIED'),
        ('b4d02aff-5fbf-5c6c-8244-bf2c1d7edf9d'::uuid, 'RL-000025', 'HR Business Partner (Human Resources Business Partner)', 'hr business partner (human resources business partner)', 'VERIFIED'),
        ('2513ee9b-8385-5df5-80e3-9a4cc30ccb34'::uuid, 'RL-000025', 'HR Generalist (Human Resources Generalist)', 'hr generalist (human resources generalist)', 'VERIFIED'),
        ('7a7b8232-1ec0-5ef0-8c77-002ac6879e01'::uuid, 'RL-000032', 'UI Developer (User Interface Developer)', 'ui developer (user interface developer)', 'VERIFIED')
    )
    SELECT count(*) INTO v_cnt
    FROM ssks.role_aliases ra
    JOIN expected_updates e
      ON e.alias_id = ra.alias_id
     AND ra.role_id = e.old_role_id
     AND ra.alias_text = e.alias_text
     AND ra.normalized_alias = e.normalized_alias
     AND ra.verification_status = e.verification_status;
    IF v_cnt <> 32 THEN
        RAISE EXCEPTION 'Aborting sync: expected 32 matching pre-sync reassignment rows, found %', v_cnt;
    END IF;

    -- Verify all 21 removal aliases match expected pre-sync ownership and text.
    WITH expected_deletes(alias_id, old_role_id, alias_text, normalized_alias, verification_status) AS (
        VALUES
        ('7c380a3f-dacb-50fb-8068-3130712c1cd3'::uuid, 'RL-000034', 'Data Science Intern', 'data science intern', 'VERIFIED'),
        ('ce84acde-737a-5cf6-aed1-f15305f9390f'::uuid, 'RL-000014', 'senior project manager', 'senior project manager', 'VERIFIED'),
        ('71f3411e-2ee8-5848-bffc-4f9f12ed2e04'::uuid, 'RL-000004', 'compensation lead', 'compensation lead', 'VERIFIED'),
        ('42b8732a-78bc-5240-a112-4af9ee7c89c8'::uuid, 'RL-000012', 'IT security chief', 'it security chief', 'VERIFIED'),
        ('2217a407-c5a0-5d69-893c-f930e98e6259'::uuid, 'RL-000012', 'ICT security chief', 'ict security chief', 'VERIFIED'),
        ('6b4e120a-b687-57c1-8bc4-a166043c01a6'::uuid, 'RL-000008', 'embedded software developerl embedded systems engineer', 'embedded software developerl embedded systems engineer', 'VERIFIED'),
        ('13c7ec77-bc03-5c6a-a5e0-d8b9cb157d89'::uuid, 'RL-000030', 'UI Designer (User Interface Designer)', 'ui designer (user interface designer)', 'VERIFIED'),
        ('bd97d003-9680-5a95-bacc-85fa865ee0e2'::uuid, 'RL-000031', 'User Experience Designer (UX Designer)', 'user experience designer (ux designer)', 'VERIFIED'),
        ('ed534938-0a55-5822-acd1-3878d21dd780'::uuid, 'RL-000031', 'User Interface Designer (UI Designer)', 'user interface designer (ui designer)', 'VERIFIED'),
        ('bfa654dd-ba15-527a-a0fd-69a761bd3206'::uuid, 'RL-000030', 'Software Requirements Engineer (SRE)', 'software requirements engineer (sre)', 'VERIFIED'),
        ('bb6e7854-b5be-5df1-a12b-1d01804de757'::uuid, 'RL-000033', 'Project Manager (PM)', 'project manager (pm)', 'VERIFIED'),
        ('a78437c1-2bb4-5521-8002-648f908b019c'::uuid, 'RL-000020', 'BD Manager (Business Development Manager)', 'bd manager (business development manager)', 'VERIFIED'),
        ('497e784d-fc67-5d3d-83d9-e9ce9eda9588'::uuid, 'RL-000031', 'Bug Bounty Hunter', 'bug bounty hunter', 'VERIFIED'),
        ('14f3301d-d661-539d-83fe-dd55b2a43c17'::uuid, 'RL-000031', 'Malware Analyst', 'malware analyst', 'VERIFIED'),
        ('46d6c4ab-3c0e-52f1-883a-00c21b63e339'::uuid, 'RL-000031', 'Software Installer', 'software installer', 'VERIFIED'),
        ('738bd874-95c0-5c50-b7b6-8010745e09c6'::uuid, 'RL-000032', 'Tableau Developer', 'tableau developer', 'VERIFIED'),
        ('e1d49055-c84c-5963-a822-2eca8f2f7d78'::uuid, 'RL-000029', 'Digital Solutions Manager', 'digital solutions manager', 'VERIFIED'),
        ('95921d02-7f5c-5efc-b3d5-fbe2df10219d'::uuid, 'RL-000029', 'Scientist', 'scientist', 'VERIFIED'),
        ('8352a6ab-fb52-58c7-a035-a9830e9cda32'::uuid, 'RL-000025', 'Prisoner Classification Interviewer', 'prisoner classification interviewer', 'VERIFIED'),
        ('63df68ee-0f62-5d5b-8a2e-5677075a729e'::uuid, 'RL-000025', 'Enlisted Advisor', 'enlisted advisor', 'VERIFIED'),
        ('cfba5c1b-516b-58ea-8122-5ed38bd019fa'::uuid, 'RL-000025', 'Business Intelligence Engineer', 'business intelligence engineer', 'VERIFIED')
    )
    SELECT count(*) INTO v_cnt
    FROM ssks.role_aliases ra
    JOIN expected_deletes e
      ON e.alias_id = ra.alias_id
     AND ra.role_id = e.old_role_id
     AND ra.alias_text = e.alias_text
     AND ra.normalized_alias = e.normalized_alias
     AND ra.verification_status = e.verification_status;
    IF v_cnt <> 21 THEN
        RAISE EXCEPTION 'Aborting sync: expected 21 matching pre-sync removal rows, found %', v_cnt;
    END IF;

    -- Verify none of the 10 new aliases already exist or collide with canonical roles.
    WITH planned_inserts(alias_id, normalized_alias) AS (
        VALUES
        ('6ffb8684-5cfe-55f6-bd68-2497e5ee3aca'::uuid, 'nlp engineer'),
        ('5b47b87a-2e55-509f-be61-9a0e9821148f'::uuid, 'mlops engineer'),
        ('bef93546-f40c-5e94-96bb-7482e6ba210d'::uuid, 'devsecops engineer'),
        ('66d07105-4e8d-5a4c-bb55-05c8a00035ee'::uuid, 'application security engineer'),
        ('a1407e16-516c-5b15-8b71-6de082612e5f'::uuid, 'appsec engineer'),
        ('930556e5-881d-5655-b505-d6b1f4178bc3'::uuid, 'ios developer'),
        ('fac8eaf1-83a5-58c6-9f2b-976c11e72b3e'::uuid, 'android developer'),
        ('407a82c0-b72e-5777-995d-3beb5f550bf2'::uuid, 'solutions architect'),
        ('b5ce19cb-77ee-5d10-b345-6c4ed5e1a1de'::uuid, 'soc analyst'),
        ('85266d87-25c3-5fe8-a8d7-933614af54d4'::uuid, 'cybersecurity specialist')
    )
    SELECT count(*) INTO v_cnt
    FROM ssks.role_aliases ra
    JOIN planned_inserts p
      ON ra.alias_id = p.alias_id OR ra.normalized_alias = p.normalized_alias;
    IF v_cnt <> 0 THEN
        RAISE EXCEPTION 'Aborting sync: % planned new role alias(es) already exist', v_cnt;
    END IF;
END $$;

-- Step 1: Reassign 32 high-confidence misplaced aliases with SRC-SSKS_CURATION provenance.
DO $$
DECLARE
    v_rows integer;
BEGIN
    WITH updates(alias_id, old_role_id, new_role_id, alias_text, normalized_alias) AS (
        VALUES
        ('21a2d6ac-af20-5500-97a1-483bba6452c6'::uuid, 'RL-000032', 'RL-000036', 'Back End Developer', 'back end developer'),
        ('1b74b9ff-d736-5456-bbd5-b3e4b16af858'::uuid, 'RL-000032', 'RL-000036', 'Back End Engineer', 'back end engineer'),
        ('174c5c09-1138-5ded-bc49-b8d5aff3595e'::uuid, 'RL-000032', 'RL-000036', 'Back End Software Engineer', 'back end software engineer'),
        ('84ba6945-d7f6-5ccb-bba3-d7e05d5e2b5d'::uuid, 'RL-000032', 'RL-000037', 'Front End Developer', 'front end developer'),
        ('bfeb4045-8cd2-525c-9800-9d2a05b2d901'::uuid, 'RL-000032', 'RL-000037', 'Front End Engineer', 'front end engineer'),
        ('9ef7a7c2-7d16-5add-8a33-5e7add123abc'::uuid, 'RL-000032', 'RL-000037', 'Front End React Developer', 'front end react developer'),
        ('c3f874d0-5073-5c9a-8065-533439540f82'::uuid, 'RL-000032', 'RL-000037', 'Front End Software Engineer', 'front end software engineer'),
        ('561390db-cb35-5f07-a2d0-4e1f6eb59094'::uuid, 'RL-000032', 'RL-000037', 'Front End Web Developer', 'front end web developer'),
        ('09f6fe58-6092-5377-b5b0-f85cb15107a0'::uuid, 'RL-000030', 'RL-000038', 'Full Stack Engineer', 'full stack engineer'),
        ('33970b98-73c8-5499-b2ec-35d47de4d09c'::uuid, 'RL-000030', 'RL-000038', 'Full Stack Software Engineer', 'full stack software engineer'),
        ('72fe5ec8-420b-5aad-9d39-44ea77433284'::uuid, 'RL-000032', 'RL-000038', 'Full Stack Web Developer', 'full stack web developer'),
        ('4f2e0a20-4fdb-5fb5-89ce-194f4400c342'::uuid, 'RL-000030', 'RL-000008', 'Embedded Software Engineer', 'embedded software engineer'),
        ('a6d051b5-4dd2-58b7-a080-e54815847214'::uuid, 'RL-000030', 'RL-000008', 'Embedded Engineer', 'embedded engineer'),
        ('02accd74-c8c6-59de-abd2-e62c98d21a6a'::uuid, 'RL-000028', 'RL-000048', 'Cybersecurity Engineer', 'cybersecurity engineer'),
        ('5f71629b-30d8-56b3-a528-fa38ec8c93bc'::uuid, 'RL-000031', 'RL-000044', 'Test Automation Engineer', 'test automation engineer'),
        ('6cbc16c5-3d14-5384-9d15-9ff1ee7037ec'::uuid, 'RL-000031', 'RL-000044', 'Automation Tester', 'automation tester'),
        ('f0b048c7-b965-58dd-b897-61ec122edd6a'::uuid, 'RL-000031', 'RL-000044', 'Quality Assurance Automation Engineer (QA Automation Engineer)', 'quality assurance automation engineer (qa automation engineer)'),
        ('58e7aa72-cf5e-555b-ad2d-28a0ad56477f'::uuid, 'RL-000030', 'RL-000005', 'Extract Transform Load Developer', 'extract transform load developer'),
        ('7cbee865-b439-5319-89d7-6ed610d40b23'::uuid, 'RL-000030', 'RL-000075', 'Application Integration Engineer', 'application integration engineer'),
        ('7b4fcd92-a314-572b-b65b-d77d4749ca82'::uuid, 'RL-000030', 'RL-000040', 'Mobile Device Developer', 'mobile device developer'),
        ('8c4a4e82-1eec-5678-b508-7bf113a53a8f'::uuid, 'RL-000025', 'RL-000082', 'HRIS Analyst (Human Resources Information System Analyst)', 'hris analyst (human resources information system analyst)'),
        ('a3015b90-3a22-51c7-9145-c3343d26278d'::uuid, 'RL-000030', 'RL-000039', 'DevOps Engineer (Development Operations Engineer)', 'devops engineer (development operations engineer)'),
        ('d3364e94-3e47-55ab-962e-27c147f4355a'::uuid, 'RL-000030', 'RL-000039', 'DevOps Developer (Development and Operations Developer)', 'devops developer (development and operations developer)'),
        ('a58ae0ad-213f-50c4-9a8c-48b8b916efdf'::uuid, 'RL-000029', 'RL-000047', 'AI Engineer (Artificial Intelligence Engineer)', 'ai engineer (artificial intelligence engineer)'),
        ('24bb8888-e8cb-543c-8c15-1e38ddaab632'::uuid, 'RL-000029', 'RL-000047', 'Artificial Intelligence Specialist (AI Specialist)', 'artificial intelligence specialist (ai specialist)'),
        ('7b287654-953f-5557-9285-bd482c65e53a'::uuid, 'RL-000030', 'RL-000047', 'AI Specialist (Artificial Intelligence Specialist)', 'ai specialist (artificial intelligence specialist)'),
        ('ec4d3530-48e7-51fb-bcd1-ea77076aa85e'::uuid, 'RL-000029', 'RL-000047', 'NLP Engineer (Natural Language Processing Engineer)', 'nlp engineer (natural language processing engineer)'),
        ('a047d32f-1056-5b57-bd2b-cfe38a4cf293'::uuid, 'RL-000030', 'RL-000031', 'Software Quality Engineer (SQE)', 'software quality engineer (sqe)'),
        ('6bb38626-6d6c-51ea-97af-cb6364697523'::uuid, 'RL-000031', 'RL-000045', 'User Interface and User Experience Designer (UI/UX Designer)', 'user interface and user experience designer (ui/ux designer)'),
        ('b4d02aff-5fbf-5c6c-8244-bf2c1d7edf9d'::uuid, 'RL-000025', 'RL-000051', 'HR Business Partner (Human Resources Business Partner)', 'hr business partner (human resources business partner)'),
        ('2513ee9b-8385-5df5-80e3-9a4cc30ccb34'::uuid, 'RL-000025', 'RL-000052', 'HR Generalist (Human Resources Generalist)', 'hr generalist (human resources generalist)'),
        ('7a7b8232-1ec0-5ef0-8c77-002ac6879e01'::uuid, 'RL-000032', 'RL-000037', 'UI Developer (User Interface Developer)', 'ui developer (user interface developer)')
    )
    UPDATE ssks.role_aliases AS ra
       SET role_id = u.new_role_id,
           source_id = 'c77d3f89-c870-552e-8dc4-186309a1b203'::uuid
      FROM updates AS u
     WHERE ra.alias_id = u.alias_id
       AND ra.role_id = u.old_role_id
       AND ra.alias_text = u.alias_text
       AND ra.normalized_alias = u.normalized_alias;

    GET DIAGNOSTICS v_rows = ROW_COUNT;
    IF v_rows <> 32 THEN
        RAISE EXCEPTION 'Expected 32 reassigned role_aliases rows, got %', v_rows;
    END IF;
END $$;

-- Step 2: Delete 21 verified-erroneous / seniority-contaminated / malformed role aliases.
DO $$
DECLARE
    v_rows integer;
BEGIN
    WITH targets(alias_id, old_role_id, alias_text, normalized_alias) AS (
        VALUES
        ('7c380a3f-dacb-50fb-8068-3130712c1cd3'::uuid, 'RL-000034', 'Data Science Intern', 'data science intern'),
        ('ce84acde-737a-5cf6-aed1-f15305f9390f'::uuid, 'RL-000014', 'senior project manager', 'senior project manager'),
        ('71f3411e-2ee8-5848-bffc-4f9f12ed2e04'::uuid, 'RL-000004', 'compensation lead', 'compensation lead'),
        ('42b8732a-78bc-5240-a112-4af9ee7c89c8'::uuid, 'RL-000012', 'IT security chief', 'it security chief'),
        ('2217a407-c5a0-5d69-893c-f930e98e6259'::uuid, 'RL-000012', 'ICT security chief', 'ict security chief'),
        ('6b4e120a-b687-57c1-8bc4-a166043c01a6'::uuid, 'RL-000008', 'embedded software developerl embedded systems engineer', 'embedded software developerl embedded systems engineer'),
        ('13c7ec77-bc03-5c6a-a5e0-d8b9cb157d89'::uuid, 'RL-000030', 'UI Designer (User Interface Designer)', 'ui designer (user interface designer)'),
        ('bd97d003-9680-5a95-bacc-85fa865ee0e2'::uuid, 'RL-000031', 'User Experience Designer (UX Designer)', 'user experience designer (ux designer)'),
        ('ed534938-0a55-5822-acd1-3878d21dd780'::uuid, 'RL-000031', 'User Interface Designer (UI Designer)', 'user interface designer (ui designer)'),
        ('bfa654dd-ba15-527a-a0fd-69a761bd3206'::uuid, 'RL-000030', 'Software Requirements Engineer (SRE)', 'software requirements engineer (sre)'),
        ('bb6e7854-b5be-5df1-a12b-1d01804de757'::uuid, 'RL-000033', 'Project Manager (PM)', 'project manager (pm)'),
        ('a78437c1-2bb4-5521-8002-648f908b019c'::uuid, 'RL-000020', 'BD Manager (Business Development Manager)', 'bd manager (business development manager)'),
        ('497e784d-fc67-5d3d-83d9-e9ce9eda9588'::uuid, 'RL-000031', 'Bug Bounty Hunter', 'bug bounty hunter'),
        ('14f3301d-d661-539d-83fe-dd55b2a43c17'::uuid, 'RL-000031', 'Malware Analyst', 'malware analyst'),
        ('46d6c4ab-3c0e-52f1-883a-00c21b63e339'::uuid, 'RL-000031', 'Software Installer', 'software installer'),
        ('738bd874-95c0-5c50-b7b6-8010745e09c6'::uuid, 'RL-000032', 'Tableau Developer', 'tableau developer'),
        ('e1d49055-c84c-5963-a822-2eca8f2f7d78'::uuid, 'RL-000029', 'Digital Solutions Manager', 'digital solutions manager'),
        ('95921d02-7f5c-5efc-b3d5-fbe2df10219d'::uuid, 'RL-000029', 'Scientist', 'scientist'),
        ('8352a6ab-fb52-58c7-a035-a9830e9cda32'::uuid, 'RL-000025', 'Prisoner Classification Interviewer', 'prisoner classification interviewer'),
        ('63df68ee-0f62-5d5b-8a2e-5677075a729e'::uuid, 'RL-000025', 'Enlisted Advisor', 'enlisted advisor'),
        ('cfba5c1b-516b-58ea-8122-5ed38bd019fa'::uuid, 'RL-000025', 'Business Intelligence Engineer', 'business intelligence engineer')
    )
    DELETE FROM ssks.role_aliases AS ra
    USING targets AS t
    WHERE ra.alias_id = t.alias_id
      AND ra.role_id = t.old_role_id
      AND ra.alias_text = t.alias_text
      AND ra.normalized_alias = t.normalized_alias;

    GET DIAGNOSTICS v_rows = ROW_COUNT;
    IF v_rows <> 21 THEN
        RAISE EXCEPTION 'Expected 21 deleted role_aliases rows, got %', v_rows;
    END IF;
END $$;

-- Step 3: Insert 10 missing IT role aliases with SRC-SSKS_CURATION provenance.
DO $$
DECLARE
    v_rows integer;
BEGIN
    INSERT INTO ssks.role_aliases (alias_id, role_id, alias_text, normalized_alias, source_id, verification_status)
    SELECT v.alias_id, v.role_id, v.alias_text, v.normalized_alias, v.source_id, v.verification_status
    FROM (
        VALUES
        ('6ffb8684-5cfe-55f6-bd68-2497e5ee3aca'::uuid, 'RL-000047', 'NLP Engineer', 'nlp engineer', 'c77d3f89-c870-552e-8dc4-186309a1b203'::uuid, 'VERIFIED'),
        ('5b47b87a-2e55-509f-be61-9a0e9821148f'::uuid, 'RL-000046', 'MLOps Engineer', 'mlops engineer', 'c77d3f89-c870-552e-8dc4-186309a1b203'::uuid, 'VERIFIED'),
        ('bef93546-f40c-5e94-96bb-7482e6ba210d'::uuid, 'RL-000039', 'DevSecOps Engineer', 'devsecops engineer', 'c77d3f89-c870-552e-8dc4-186309a1b203'::uuid, 'VERIFIED'),
        ('66d07105-4e8d-5a4c-bb55-05c8a00035ee'::uuid, 'RL-000048', 'Application Security Engineer', 'application security engineer', 'c77d3f89-c870-552e-8dc4-186309a1b203'::uuid, 'VERIFIED'),
        ('a1407e16-516c-5b15-8b71-6de082612e5f'::uuid, 'RL-000048', 'AppSec Engineer', 'appsec engineer', 'c77d3f89-c870-552e-8dc4-186309a1b203'::uuid, 'VERIFIED'),
        ('930556e5-881d-5655-b505-d6b1f4178bc3'::uuid, 'RL-000040', 'iOS Developer', 'ios developer', 'c77d3f89-c870-552e-8dc4-186309a1b203'::uuid, 'VERIFIED'),
        ('fac8eaf1-83a5-58c6-9f2b-976c11e72b3e'::uuid, 'RL-000040', 'Android Developer', 'android developer', 'c77d3f89-c870-552e-8dc4-186309a1b203'::uuid, 'VERIFIED'),
        ('407a82c0-b72e-5777-995d-3beb5f550bf2'::uuid, 'RL-000070', 'Solutions Architect', 'solutions architect', 'c77d3f89-c870-552e-8dc4-186309a1b203'::uuid, 'VERIFIED'),
        ('b5ce19cb-77ee-5d10-b345-6c4ed5e1a1de'::uuid, 'RL-000028', 'SOC Analyst', 'soc analyst', 'c77d3f89-c870-552e-8dc4-186309a1b203'::uuid, 'VERIFIED'),
        ('85266d87-25c3-5fe8-a8d7-933614af54d4'::uuid, 'RL-000028', 'Cybersecurity Specialist', 'cybersecurity specialist', 'c77d3f89-c870-552e-8dc4-186309a1b203'::uuid, 'VERIFIED')
    ) AS v(alias_id, role_id, alias_text, normalized_alias, source_id, verification_status);

    GET DIAGNOSTICS v_rows = ROW_COUNT;
    IF v_rows <> 10 THEN
        RAISE EXCEPTION 'Expected 10 inserted role_aliases rows, got %', v_rows;
    END IF;
END $$;

-- Step 4: Add missing DOM-IT domain mapping for RL-000094 (Robotics Software Engineer).
DO $$
DECLARE
    v_rows integer;
BEGIN
    INSERT INTO ssks.role_domains (role_id, domain_id)
    VALUES ('RL-000094', 'DOM-IT');

    GET DIAGNOSTICS v_rows = ROW_COUNT;
    IF v_rows <> 1 THEN
        RAISE EXCEPTION 'Expected 1 inserted role_domains row, got %', v_rows;
    END IF;
END $$;

-- Guard 2: Post-mutation in-transaction integrity checks before committing.
DO $$
DECLARE
    v_cnt integer;
BEGIN
    SELECT count(*) INTO v_cnt FROM ssks.roles;
    IF v_cnt <> 94 THEN
        RAISE EXCEPTION 'Post-sync invariant failed: expected 94 roles, found %', v_cnt;
    END IF;

    SELECT count(*) INTO v_cnt FROM ssks.role_external_ids;
    IF v_cnt <> 35 THEN
        RAISE EXCEPTION 'Post-sync invariant failed: expected 35 role_external_ids, found %', v_cnt;
    END IF;

    SELECT count(*) INTO v_cnt FROM ssks.role_aliases;
    IF v_cnt <> 886 THEN
        RAISE EXCEPTION 'Post-sync invariant failed: expected 886 role_aliases, found %', v_cnt;
    END IF;

    SELECT count(*) INTO v_cnt FROM ssks.role_domains;
    IF v_cnt <> 94 THEN
        RAISE EXCEPTION 'Post-sync invariant failed: expected 94 role_domains, found %', v_cnt;
    END IF;

    SELECT count(*) INTO v_cnt
    FROM (
        SELECT normalized_alias
        FROM ssks.role_aliases
        WHERE verification_status = 'VERIFIED'
        GROUP BY normalized_alias
        HAVING count(*) > 1
    ) dup;
    IF v_cnt <> 0 THEN
        RAISE EXCEPTION 'Post-sync invariant failed: found % duplicate VERIFIED normalized role aliases', v_cnt;
    END IF;

    SELECT count(*) INTO v_cnt
    FROM ssks.roles r
    JOIN ssks.role_aliases ra
      ON ra.normalized_alias = lower(trim(regexp_replace(r.preferred_name, '\s+', ' ', 'g')))
    WHERE ra.verification_status = 'VERIFIED';
    IF v_cnt <> 0 THEN
        RAISE EXCEPTION 'Post-sync invariant failed: found % canonical-vs-alias role collisions', v_cnt;
    END IF;

    SELECT count(*) INTO v_cnt
    FROM ssks.role_aliases ra
    LEFT JOIN ssks.roles r ON r.role_id = ra.role_id
    WHERE r.role_id IS NULL OR r.status <> 'ACTIVE';
    IF v_cnt <> 0 THEN
        RAISE EXCEPTION 'Post-sync invariant failed: found % role_aliases pointing to missing/inactive roles', v_cnt;
    END IF;
END $$;

COMMIT;
