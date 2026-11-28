-- 02_neon_taxonomy_sync.sql
-- Controlled Task 1 taxonomy & verified-alias remediation transaction for Neon PostgreSQL (schema ssks).
-- REVIEW CAREFULLY AND EXECUTE ONLY AFTER 01_neon_preflight.sql REPORTS ALL 'PASS' CHECKS.
-- Take a pre-sync backup snapshot (see 04_neon_recovery.sql) before committing this transaction.

BEGIN;

-- Guard 0: Acquire SHARE ROW EXCLUSIVE locks before any precondition reads so concurrent writes are blocked
-- until COMMIT/ROLLBACK while plain SELECT reads remain unblocked.
LOCK TABLE
    ssks.skills,
    ssks.roles,
    ssks.knowledge_sources,
    ssks.skill_aliases,
    ssks.role_aliases
IN SHARE ROW EXCLUSIVE MODE;

-- Guard 1: Abort immediately if pre-sync state or required canonical/source/alias preconditions do not match audited Neon state.
DO $$
DECLARE
    v_cnt integer;
BEGIN
    IF NOT EXISTS (SELECT 1 FROM information_schema.schemata WHERE schema_name = 'ssks') THEN
        RAISE EXCEPTION 'Aborting sync: schema ssks does not exist';
    END IF;

    SELECT count(*) INTO v_cnt FROM ssks.skills;
    IF v_cnt <> 1847 THEN
        RAISE EXCEPTION 'Aborting sync: expected 1847 rows in ssks.skills, found %', v_cnt;
    END IF;

    SELECT count(*) INTO v_cnt FROM ssks.roles;
    IF v_cnt <> 94 THEN
        RAISE EXCEPTION 'Aborting sync: expected 94 rows in ssks.roles, found %', v_cnt;
    END IF;

    SELECT count(*) INTO v_cnt FROM ssks.knowledge_sources;
    IF v_cnt <> 4 THEN
        RAISE EXCEPTION 'Aborting sync: expected 4 pre-sync rows in ssks.knowledge_sources, found %', v_cnt;
    END IF;

    SELECT count(*) INTO v_cnt FROM ssks.skill_aliases;
    IF v_cnt <> 3375 THEN
        RAISE EXCEPTION 'Aborting sync: expected 3375 pre-sync rows in ssks.skill_aliases, found %', v_cnt;
    END IF;

    SELECT count(*) INTO v_cnt FROM ssks.role_aliases;
    IF v_cnt <> 952 THEN
        RAISE EXCEPTION 'Aborting sync: expected 952 pre-sync rows in ssks.role_aliases, found %', v_cnt;
    END IF;

    SELECT count(*) INTO v_cnt
    FROM ssks.knowledge_sources
    WHERE source_id = 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid AND source_code = 'C02_CUSTOM';
    IF v_cnt <> 1 THEN
        RAISE EXCEPTION 'Aborting sync: missing C02_CUSTOM knowledge source %', 'c89373b3-5d19-5389-abe7-8e56418158aa';
    END IF;

    SELECT count(*) INTO v_cnt
    FROM ssks.knowledge_sources
    WHERE source_id = 'c77d3f89-c870-552e-8dc4-186309a1b203'::uuid OR source_code IN ('SSKS_CURATION', 'SRC-SSKS_CURATION');
    IF v_cnt <> 0 THEN
        RAISE EXCEPTION 'Aborting sync: SSKS_CURATION source already exists (refusing duplicate sync)';
    END IF;

    WITH required_skills(skill_id) AS (
        VALUES
        ('SK-000025'),
        ('SK-000029'),
        ('SK-000033'),
        ('SK-000036'),
        ('SK-000062'),
        ('SK-000064'),
        ('SK-000075'),
        ('SK-000088'),
        ('SK-000100'),
        ('SK-000124'),
        ('SK-000125'),
        ('SK-000144'),
        ('SK-000165'),
        ('SK-000181'),
        ('SK-000249'),
        ('SK-000257'),
        ('SK-000284'),
        ('SK-000300'),
        ('SK-000317'),
        ('SK-000345'),
        ('SK-000354'),
        ('SK-000370'),
        ('SK-000378'),
        ('SK-000394'),
        ('SK-000410'),
        ('SK-000448'),
        ('SK-000461'),
        ('SK-000463'),
        ('SK-000476'),
        ('SK-000488'),
        ('SK-000499'),
        ('SK-000509'),
        ('SK-000540'),
        ('SK-000548'),
        ('SK-000549'),
        ('SK-000555'),
        ('SK-000557'),
        ('SK-000568'),
        ('SK-000591'),
        ('SK-000616'),
        ('SK-000639'),
        ('SK-000647'),
        ('SK-000662'),
        ('SK-000691'),
        ('SK-000718'),
        ('SK-000722'),
        ('SK-000746'),
        ('SK-000790'),
        ('SK-000836'),
        ('SK-000844'),
        ('SK-000860'),
        ('SK-000862'),
        ('SK-000865'),
        ('SK-000875'),
        ('SK-000893'),
        ('SK-000909'),
        ('SK-000919'),
        ('SK-001036'),
        ('SK-001190'),
        ('SK-001208'),
        ('SK-001215'),
        ('SK-001219'),
        ('SK-001222'),
        ('SK-001244'),
        ('SK-001444'),
        ('SK-001451'),
        ('SK-001540'),
        ('SK-001541'),
        ('SK-001573'),
        ('SK-001608'),
        ('SK-001614'),
        ('SK-001616'),
        ('SK-001649'),
        ('SK-001656'),
        ('SK-001703'),
        ('SK-001881'),
        ('SK-001882'),
        ('SK-001883'),
        ('SK-001884')
    )
    SELECT count(*) INTO v_cnt
    FROM ssks.skills s
    JOIN required_skills rs ON rs.skill_id = s.skill_id
    WHERE s.status = 'ACTIVE';
    IF v_cnt <> 79 THEN
        RAISE EXCEPTION 'Aborting sync: expected 79 ACTIVE canonical skills, found %', v_cnt;
    END IF;

    WITH required_roles(role_id) AS (
        VALUES
        ('RL-000006'),
        ('RL-000007'),
        ('RL-000011'),
        ('RL-000014'),
        ('RL-000015'),
        ('RL-000016'),
        ('RL-000018'),
        ('RL-000020'),
        ('RL-000022'),
        ('RL-000024'),
        ('RL-000025'),
        ('RL-000026'),
        ('RL-000027'),
        ('RL-000028'),
        ('RL-000030'),
        ('RL-000031'),
        ('RL-000032'),
        ('RL-000033'),
        ('RL-000034'),
        ('RL-000036'),
        ('RL-000037'),
        ('RL-000039'),
        ('RL-000041'),
        ('RL-000043'),
        ('RL-000044'),
        ('RL-000051'),
        ('RL-000052'),
        ('RL-000055'),
        ('RL-000068'),
        ('RL-000072'),
        ('RL-000074'),
        ('RL-000075'),
        ('RL-000077'),
        ('RL-000078'),
        ('RL-000079'),
        ('RL-000080'),
        ('RL-000081'),
        ('RL-000082'),
        ('RL-000083'),
        ('RL-000084'),
        ('RL-000085'),
        ('RL-000086'),
        ('RL-000087'),
        ('RL-000088'),
        ('RL-000090'),
        ('RL-000092'),
        ('RL-000093')
    )
    SELECT count(*) INTO v_cnt
    FROM ssks.roles r
    JOIN required_roles rr ON rr.role_id = r.role_id
    WHERE r.status = 'ACTIVE';
    IF v_cnt <> 47 THEN
        RAISE EXCEPTION 'Aborting sync: expected 47 ACTIVE canonical roles, found %', v_cnt;
    END IF;

    WITH expected_sk_updates(alias_id, legacy_id, old_skill_id, new_skill_id, alias_text, normalized_alias, new_source_id) AS (
        VALUES
        ('35ded524-9dd1-5e22-97be-f3674a58933b'::uuid, 'AL-001885', 'SK-000062', 'SK-001208', '.NET', '.net', 'c77d3f89-c870-552e-8dc4-186309a1b203'::uuid),
        ('addf9aee-a43b-5e91-b743-a3205c6aba4f'::uuid, 'AL-001886', 'SK-000062', 'SK-001451', 'Visual Studio .NET', 'visual studio .net', 'c77d3f89-c870-552e-8dc4-186309a1b203'::uuid),
        ('5bf7d3e1-67c8-5017-a78a-a98a45ca9f9a'::uuid, 'AL-001887', 'SK-000062', 'SK-001219', 'Visual Studio', 'visual studio', 'c77d3f89-c870-552e-8dc4-186309a1b203'::uuid),
        ('5cf3e6e0-60bc-5791-9a9a-42347eb66dbe'::uuid, 'AL-001967', 'SK-000075', 'SK-000862', 'MS Excel', 'ms excel', 'c77d3f89-c870-552e-8dc4-186309a1b203'::uuid),
        ('7c295dc2-10ea-5a88-b933-c4b8ce126258'::uuid, 'AL-001971', 'SK-000075', 'SK-001036', 'Lotus 1-2-3', 'lotus 1-2-3', 'c77d3f89-c870-552e-8dc4-186309a1b203'::uuid),
        ('aaa2d2c1-ebb4-5f72-b786-87809a16ecea'::uuid, 'AL-001978', 'SK-000075', 'SK-000862', 'Microsoft Office Excel', 'microsoft office excel', 'c77d3f89-c870-552e-8dc4-186309a1b203'::uuid),
        ('3561d1f3-062a-598b-ad96-4fa60d55d701'::uuid, 'AL-002164', 'SK-000100', 'SK-000865', 'Microsoft Office PowerPoint', 'microsoft office powerpoint', 'c77d3f89-c870-552e-8dc4-186309a1b203'::uuid),
        ('ecac3b6d-e571-56ac-b654-439b33cdbe3a'::uuid, 'AL-003265', 'SK-000370', 'SK-000124', 'data analysis', 'data analysis', 'c77d3f89-c870-552e-8dc4-186309a1b203'::uuid),
        ('d24a3e14-851c-5db5-916b-dc4e973836b8'::uuid, 'AL-003334', 'SK-000378', 'SK-000875', 'Microsoft Office Word', 'microsoft office word', 'c77d3f89-c870-552e-8dc4-186309a1b203'::uuid),
        ('34aba231-cc88-5164-8b02-d33353b3c669'::uuid, 'AL-003728', 'SK-000461', 'SK-001656', 'XPath', 'xpath', 'c77d3f89-c870-552e-8dc4-186309a1b203'::uuid),
        ('b3636f35-229f-54aa-b258-9878f4e2f7ac'::uuid, 'AL-003947', 'SK-000499', 'SK-001616', 'Adaptive Server Enterprise', 'adaptive server enterprise', 'c77d3f89-c870-552e-8dc4-186309a1b203'::uuid),
        ('54ccefca-539f-5efa-a88b-b1427172f018'::uuid, 'AL-003958', 'SK-000499', 'SK-000893', 'Peoplesoft', 'peoplesoft', 'c77d3f89-c870-552e-8dc4-186309a1b203'::uuid),
        ('adcdf289-0192-561d-8c50-2b0cbbed7725'::uuid, 'AL-003971', 'SK-000499', 'SK-000919', 'SQL', 'sql', 'c77d3f89-c870-552e-8dc4-186309a1b203'::uuid),
        ('57792a7d-e081-5231-993f-cfed14093500'::uuid, 'AL-004196', 'SK-000549', 'SK-000029', 'Agile', 'agile', 'c77d3f89-c870-552e-8dc4-186309a1b203'::uuid),
        ('0e4761e6-2cdc-53e0-83bc-84faca06e60e'::uuid, 'AL-004229', 'SK-000557', 'SK-001703', 'Extensible Stylesheet Language', 'extensible stylesheet language', 'c77d3f89-c870-552e-8dc4-186309a1b203'::uuid)
    )
    SELECT count(*) INTO v_cnt
    FROM ssks.skill_aliases sa
    JOIN expected_sk_updates e
      ON e.alias_id = sa.alias_id
     AND sa.skill_id = e.old_skill_id
     AND sa.alias_text = e.alias_text
     AND sa.normalized_alias = e.normalized_alias
     AND sa.source_id IS NULL
     AND sa.verification_status = 'VERIFIED';
    IF v_cnt <> 15 THEN
        RAISE EXCEPTION 'Aborting sync: expected 15 matching skill_aliases UPDATE rows, found %', v_cnt;
    END IF;

    WITH expected_sk_deletes(alias_id, legacy_id, skill_id, alias_text, normalized_alias, source_id, verification_status) AS (
        VALUES
        ('09bdd001-ca2e-51a0-bbdf-3e77e744d7b9'::uuid, 'AL-000837', 'SK-000036', 'Ruby', 'ruby', NULL::uuid, 'VERIFIED'),
        ('46e0cc53-1d7d-5872-9de9-bbfec8b3f541'::uuid, 'AL-000924', 'SK-000125', 'Prolog', 'prolog', NULL::uuid, 'VERIFIED'),
        ('ced8d3fa-cf10-5d85-98e8-4701e09001e0'::uuid, 'AL-001081', 'SK-000284', 'Puppet', 'puppet', NULL::uuid, 'VERIFIED'),
        ('8a5b759b-7cd7-5e94-bb6c-069fcf950b66'::uuid, 'AL-001348', 'SK-000555', 'cloud security and compliance', 'cloud security and compliance', NULL::uuid, 'VERIFIED'),
        ('e7af12d2-5c19-53ae-9431-4384ec500b0f'::uuid, 'AL-001440', 'SK-000647', 'Apache Hadoop', 'apache hadoop', NULL::uuid, 'VERIFIED'),
        ('649f3310-104b-56fd-b1e8-cf98d52432ed'::uuid, 'AL-001455', 'SK-000662', 'Pascal', 'pascal', NULL::uuid, 'VERIFIED'),
        ('4fcbad53-68aa-5f43-ba20-d21f7a38abe8'::uuid, 'AL-001765', 'SK-000025', 'employment law', 'employment law', NULL::uuid, 'VERIFIED'),
        ('3e6ca5f5-5663-559a-8116-7a242c3e3867'::uuid, 'AL-001793', 'SK-000033', 'sales strategies', 'sales strategies', NULL::uuid, 'VERIFIED'),
        ('d16fe746-af85-57ec-836b-e9c5ac4f6804'::uuid, 'AL-001896', 'SK-000064', 'business analytics', 'business analytics', NULL::uuid, 'VERIFIED'),
        ('db161aa8-8a62-5d99-87f7-a891b717e498'::uuid, 'AL-001958', 'SK-000075', 'Google Sheets', 'google sheets', NULL::uuid, 'VERIFIED'),
        ('6841db70-edaf-54b3-a305-dcd46339ce85'::uuid, 'AL-002033', 'SK-000088', 'plan events', 'plan events', NULL::uuid, 'VERIFIED'),
        ('c2737e53-c457-500a-aad0-3ef581f45217'::uuid, 'AL-002149', 'SK-000100', 'Google Slides', 'google slides', NULL::uuid, 'VERIFIED'),
        ('4190ed6e-00a5-5e30-a409-02f40cb44e0c'::uuid, 'AL-002347', 'SK-000144', 'supervise staff', 'supervise staff', NULL::uuid, 'VERIFIED'),
        ('0e1befe4-0d08-592a-856b-0de05656e770'::uuid, 'AL-002441', 'SK-000165', 'Mocha', 'mocha', NULL::uuid, 'VERIFIED'),
        ('40770e35-45f1-5a0f-8962-9fac15ed28be'::uuid, 'AL-002519', 'SK-000181', 'Smalltalk', 'smalltalk', NULL::uuid, 'VERIFIED'),
        ('33144bee-fba2-5211-85f9-2b350b4d50c7'::uuid, 'AL-002808', 'SK-000249', 'process data', 'process data', NULL::uuid, 'VERIFIED'),
        ('d3be3655-ece9-5812-b8c9-3256338a6c5c'::uuid, 'AL-003005', 'SK-000300', 'Hybrid model', 'hybrid model', NULL::uuid, 'VERIFIED'),
        ('58ddac2e-2750-5e82-9a96-64d742ea72a3'::uuid, 'AL-003053', 'SK-000317', 'Eclipse', 'eclipse', NULL::uuid, 'VERIFIED'),
        ('688db00d-174b-5f79-8f3d-743d4b5624de'::uuid, 'AL-003055', 'SK-000317', 'Eclipse IDE', 'eclipse ide', NULL::uuid, 'VERIFIED'),
        ('39b0119e-8f77-59f5-9745-72fa24144386'::uuid, 'AL-003144', 'SK-000345', 'Selenium', 'selenium', NULL::uuid, 'VERIFIED'),
        ('9d7f7612-e17a-5297-88b2-0bdff2a0ec6c'::uuid, 'AL-003271', 'SK-000370', 'big data', 'big data', NULL::uuid, 'VERIFIED'),
        ('610e611b-e9b1-5231-84be-6a2cb2acd17f'::uuid, 'AL-003272', 'SK-000370', 'metadata', 'metadata', NULL::uuid, 'VERIFIED'),
        ('1c018173-fc20-5650-a32b-988f2ff9b3a5'::uuid, 'AL-003314', 'SK-000378', 'Google Docs', 'google docs', NULL::uuid, 'VERIFIED'),
        ('30575f84-3bd9-5941-9cd0-f25a8b7a6fb4'::uuid, 'AL-003393', 'SK-000394', 'market analysis', 'market analysis', NULL::uuid, 'VERIFIED'),
        ('34422450-6c07-5c9f-9203-88ac581181fc'::uuid, 'AL-003676', 'SK-000448', 'SPARQL', 'sparql', NULL::uuid, 'VERIFIED'),
        ('0f66815b-180d-58b7-81bd-0c5672c86e58'::uuid, 'AL-003752', 'SK-000463', 'NOC', 'noc', NULL::uuid, 'VERIFIED'),
        ('fe3c2f00-2cd1-5969-a2b9-a92fa376a9d0'::uuid, 'AL-003767', 'SK-000463', 'git', 'git', NULL::uuid, 'VERIFIED'),
        ('82217e0b-3bd5-561d-bb42-2d03ddb61094'::uuid, 'AL-003839', 'SK-000476', 'active listening', 'active listening', NULL::uuid, 'VERIFIED'),
        ('0a7fa786-fcbc-5a79-9f68-100a575d8590'::uuid, 'AL-004016', 'SK-000509', 'market research', 'market research', NULL::uuid, 'VERIFIED'),
        ('a713b9bb-4147-53ad-8b99-90c946d343ef'::uuid, 'AL-004167', 'SK-000540', 'SAP ERP', 'sap erp', NULL::uuid, 'VERIFIED'),
        ('dcacd5d4-1d78-5e63-aca7-d909621c469e'::uuid, 'AL-004192', 'SK-000548', 'Swift', 'swift', NULL::uuid, 'VERIFIED'),
        ('6fc11f41-99c2-5d99-90c9-fe9df3fa2935'::uuid, 'AL-004231', 'SK-000557', 'CSS', 'css', NULL::uuid, 'VERIFIED'),
        ('0cafecf0-be7a-5aaa-b6f1-98edb3eaa33b'::uuid, 'AL-004386', 'SK-000591', 'Python', 'python', NULL::uuid, 'VERIFIED'),
        ('aa9066bd-9f46-582a-895d-f1867578a4c7'::uuid, 'AL-004613', 'SK-000639', 'Cobol', 'cobol', NULL::uuid, 'VERIFIED'),
        ('02c9feb3-528f-5b69-bdff-13d043024b7c'::uuid, 'AL-004817', 'SK-000691', 'Jenkins CI', 'jenkins ci', NULL::uuid, 'VERIFIED'),
        ('434a6de0-d436-5973-83b1-ecb447c40cc3'::uuid, 'AL-004995', 'SK-001881', 'MERN stack', 'mern stack', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('e30eb3be-50c0-5d7e-b4b2-a068756068e1'::uuid, 'AL-004997', 'SK-001882', 'MEAN stack', 'mean stack', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('3c7be198-f824-5ed9-b284-e1c4fcc297e8'::uuid, 'AL-004999', 'SK-001883', 'PERN stack', 'pern stack', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('67380add-983e-5159-8242-f3314863a48b'::uuid, 'AL-005001', 'SK-001884', 'MEVN stack', 'mevn stack', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED')
    )
    SELECT count(*) INTO v_cnt
    FROM ssks.skill_aliases sa
    JOIN expected_sk_deletes e
      ON e.alias_id = sa.alias_id
     AND sa.skill_id = e.skill_id
     AND sa.alias_text = e.alias_text
     AND sa.normalized_alias = e.normalized_alias
     AND sa.source_id IS NOT DISTINCT FROM e.source_id
     AND sa.verification_status = e.verification_status;
    IF v_cnt <> 39 THEN
        RAISE EXCEPTION 'Aborting sync: expected 39 matching skill_aliases DELETE rows, found %', v_cnt;
    END IF;

    WITH planned_sk_inserts(alias_id, legacy_id, skill_id, alias_text, normalized_alias, source_id, verification_status) AS (
        VALUES
        ('4b69ceb3-2aad-5d8f-bc44-5ca21d6c9b98'::uuid, 'AL-005005', 'SK-000790', 'AWS', 'aws', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('2378532c-b808-5636-bebc-82b9ca9ea1d3'::uuid, 'AL-005006', 'SK-000790', 'Amazon Web Services', 'amazon web services', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('0131060b-5046-5f5d-a0ed-b136b1c2924f'::uuid, 'AL-005007', 'SK-001444', 'k8s', 'k8s', 'c77d3f89-c870-552e-8dc4-186309a1b203'::uuid, 'VERIFIED'),
        ('59e3b5ad-8aed-5061-b817-72c15960a50a'::uuid, 'AL-005008', 'SK-001190', 'golang', 'golang', 'c77d3f89-c870-552e-8dc4-186309a1b203'::uuid, 'VERIFIED'),
        ('ee0e5de8-2a0b-56cc-a3cc-de879f49eaa0'::uuid, 'AL-005009', 'SK-001222', 'NodeJS', 'nodejs', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('02c4dc39-634d-59cc-a57c-1a140c98cba3'::uuid, 'AL-005010', 'SK-001222', 'Node JS', 'node js', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('50bdcb43-fa98-5bdc-8fc4-0b9a39a0a258'::uuid, 'AL-005011', 'SK-001649', 'Vue', 'vue', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('c5314f63-4e11-5397-8f09-06213740ff05'::uuid, 'AL-005012', 'SK-001649', 'VueJS', 'vuejs', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('596234a9-8813-5532-b1bc-7ae02a56075c'::uuid, 'AL-005013', 'SK-000836', 'HTML', 'html', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('586c4221-742b-5228-8ccc-d93fe585563d'::uuid, 'AL-005014', 'SK-001608', 'Redux', 'redux', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('2705b86e-4465-5876-ad91-346e05cea52a'::uuid, 'AL-005015', 'SK-001614', 'REST API', 'rest api', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('15c139f1-d368-5e0e-8088-774250c6b9d6'::uuid, 'AL-005016', 'SK-001614', 'REST APIs', 'rest apis', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('54a6a1b5-4338-5ca7-8009-e89e1f320eac'::uuid, 'AL-005017', 'SK-000860', 'Azure', 'azure', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('e9731893-1630-55f8-be6f-647821135167'::uuid, 'AL-005018', 'SK-000860', 'Microsoft Azure', 'microsoft azure', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('cc9635e9-44a4-53d8-99d6-54e6dec9e41b'::uuid, 'AL-005019', 'SK-001541', 'GCP', 'gcp', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('2b3110df-440f-50c4-824b-97c3b5a4c1e7'::uuid, 'AL-005020', 'SK-001541', 'Google Cloud', 'google cloud', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('0ce93f09-5839-5342-b343-82d47ad7a45b'::uuid, 'AL-005021', 'SK-001541', 'Google Cloud Platform', 'google cloud platform', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('e9e85b58-0005-51f7-b1e9-4ec29e82e7e0'::uuid, 'AL-005022', 'SK-001215', 'Power BI', 'power bi', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('d3fa169f-f5fd-5466-993a-4059ac8a07ca'::uuid, 'AL-005023', 'SK-001215', 'PowerBI', 'powerbi', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('2442c5f0-0458-5178-b1f6-8eecb2aae741'::uuid, 'AL-005024', 'SK-000865', 'PowerPoint', 'powerpoint', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('e68a23a2-688c-517d-8e9c-e0d7a7cfad5d'::uuid, 'AL-005025', 'SK-000865', 'MS PowerPoint', 'ms powerpoint', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('34d950fc-7551-5421-8d71-63e919a1f987'::uuid, 'AL-005026', 'SK-000862', 'Excel', 'excel', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('4586ddfe-2a44-518e-9b25-b6c6074803c9'::uuid, 'AL-005027', 'SK-000875', 'MS Word', 'ms word', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('566921a9-5671-5b1c-aafb-2c99a465ba79'::uuid, 'AL-005028', 'SK-000257', 'OOP', 'oop', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('c702ad81-1567-55d6-ac9a-6203c8fea063'::uuid, 'AL-005029', 'SK-000257', 'object-oriented programming', 'object-oriented programming', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('160d770d-0608-5103-a39a-e823ee4e3d9e'::uuid, 'AL-005030', 'SK-000257', 'object oriented programming', 'object oriented programming', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('10efbdf7-9f4d-5c9b-8a54-2c751cd85140'::uuid, 'AL-005031', 'SK-001244', 'UML', 'uml', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('05d80f21-3e04-5de8-98ed-b375f3acad31'::uuid, 'AL-005032', 'SK-001573', 'microservices', 'microservices', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('29bb6453-a442-53a9-bd21-0bf752368067'::uuid, 'AL-005033', 'SK-001540', 'Android', 'android', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('6303892d-9c64-52e8-9ced-1214392cbac3'::uuid, 'AL-005034', 'SK-000844', 'QuickBooks', 'quickbooks', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('3251db89-0132-5441-9e4f-2694e8b4d0f3'::uuid, 'AL-005035', 'SK-000909', 'SAP', 'sap', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('580d531f-0a97-5c9e-be14-4b248607cf7e'::uuid, 'AL-005036', 'SK-000718', 'UI design', 'ui design', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('dd376049-1588-59a0-be32-0289a7d3043a'::uuid, 'AL-005037', 'SK-000354', 'unit testing', 'unit testing', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('81469e73-915b-5338-9917-17ce720aca37'::uuid, 'AL-005038', 'SK-000722', 'communication', 'communication', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('11cbb33d-4a13-5d4d-a6f7-82c25609a613'::uuid, 'AL-005039', 'SK-000722', 'communication skills', 'communication skills', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('c974b7d9-cf52-52b6-835d-6d866ce91c43'::uuid, 'AL-005040', 'SK-000488', 'teamwork', 'teamwork', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('003e6195-f5c0-5a3a-a94c-cf6da4a83eba'::uuid, 'AL-005041', 'SK-000488', 'team work', 'team work', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('6ae450d3-656e-5247-a05d-9a89a353eb0c'::uuid, 'AL-005042', 'SK-000616', 'leadership', 'leadership', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('fa894cc5-c447-5547-bd75-85411e2c420a'::uuid, 'AL-005043', 'SK-000616', 'leadership skills', 'leadership skills', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('dfa4d99a-d2ec-576f-83ff-11ac0b38b167'::uuid, 'AL-005044', 'SK-000746', 'problem solving', 'problem solving', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('76f837a7-5b05-5cdc-a0d7-38ce73786924'::uuid, 'AL-005045', 'SK-000746', 'problem-solving', 'problem-solving', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('142a5914-daaf-57d8-810b-0ec3915d0774'::uuid, 'AL-005046', 'SK-000568', 'presentation skills', 'presentation skills', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('46bcf09b-082a-551c-801c-c6b4c5905320'::uuid, 'AL-005047', 'SK-000568', 'public speaking', 'public speaking', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('76806fe0-9394-5065-8e05-34b1be60faf1'::uuid, 'AL-005048', 'SK-000410', 'creativity', 'creativity', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED')
    )
    SELECT (
        (SELECT count(*)
         FROM ssks.skill_aliases sa
         WHERE sa.alias_id IN (SELECT alias_id FROM planned_sk_inserts)
            OR sa.normalized_alias IN (SELECT normalized_alias FROM planned_sk_inserts))
        + (SELECT count(*)
           FROM ssks.skills s
           JOIN planned_sk_inserts p
             ON p.normalized_alias = lower(trim(regexp_replace(s.preferred_name, '\s+', ' ', 'g'))))
    ) INTO v_cnt;
    IF v_cnt <> 0 THEN
        RAISE EXCEPTION 'Aborting sync: % planned INSERT skill aliases conflict with existing aliases or canonical names', v_cnt;
    END IF;

    WITH expected_rl_deletes(alias_id, legacy_id, role_id, alias_text, normalized_alias, source_id, verification_status) AS (
        VALUES
        ('e2c22f8b-6c9e-5611-8fed-46a7a9c3b7c2'::uuid, 'AL-000048', 'RL-000020', 'Product Manager', 'product manager', NULL::uuid, 'VERIFIED'),
        ('aeb6ea10-b2d5-5a2a-af44-d81d248521e2'::uuid, 'AL-000073', 'RL-000022', 'Accounting Manager', 'accounting manager', NULL::uuid, 'VERIFIED'),
        ('791724db-a67c-5d44-9ae6-33c341e3487b'::uuid, 'AL-000186', 'RL-000024', 'Talent Acquisition Manager', 'talent acquisition manager', NULL::uuid, 'VERIFIED'),
        ('eeb5b1da-0356-5561-853f-94cc669a722c'::uuid, 'AL-000267', 'RL-000025', 'Recruitment Consultant', 'recruitment consultant', NULL::uuid, 'VERIFIED'),
        ('2f51c36a-61ee-5dad-8afe-fefda90f8ab3'::uuid, 'AL-000290', 'RL-000026', 'Business Analyst', 'business analyst', NULL::uuid, 'VERIFIED'),
        ('4ca1f36b-fe57-59ca-97cd-f65e0005b82d'::uuid, 'AL-000298', 'RL-000026', 'Business Systems Analyst', 'business systems analyst', NULL::uuid, 'VERIFIED'),
        ('57d224bc-2651-526b-bb99-ea1f552599fd'::uuid, 'AL-000318', 'RL-000026', 'Operations Analyst', 'operations analyst', NULL::uuid, 'VERIFIED'),
        ('4482ea51-805c-5c73-a37e-57cc8576380f'::uuid, 'AL-000340', 'RL-000027', 'Compensation Analyst', 'compensation analyst', NULL::uuid, 'VERIFIED'),
        ('8d9af7b4-a55a-5a88-978a-29b0dec09741'::uuid, 'AL-000356', 'RL-000027', 'Payroll Specialist', 'payroll specialist', NULL::uuid, 'VERIFIED'),
        ('82e79d7f-6a5d-5f39-bf9f-e0bb9c1f3dea'::uuid, 'AL-000403', 'RL-000028', 'Cybersecurity Analyst', 'cybersecurity analyst', NULL::uuid, 'VERIFIED'),
        ('90455953-1fe8-5a93-8bce-157b94d696b0'::uuid, 'AL-000524', 'RL-000030', 'Embedded Systems Software Developer', 'embedded systems software developer', NULL::uuid, 'VERIFIED'),
        ('f73bd28e-3cd8-55d1-921f-02130252db28'::uuid, 'AL-000541', 'RL-000030', 'Mobile Application Developer', 'mobile application developer', NULL::uuid, 'VERIFIED'),
        ('6486ff31-16c5-5087-badb-7d4f700b8595'::uuid, 'AL-000556', 'RL-000030', 'Software Architect', 'software architect', NULL::uuid, 'VERIFIED'),
        ('c484a818-9aa7-57c4-a2ae-94cd44b3d7d1'::uuid, 'AL-000628', 'RL-000031', 'Software Tester', 'software tester', NULL::uuid, 'VERIFIED'),
        ('35740ac1-a771-5942-a4d7-35109fed8d39'::uuid, 'AL-000642', 'RL-000031', 'Technical Support Engineer', 'technical support engineer', NULL::uuid, 'VERIFIED'),
        ('4e433e4a-52a0-5323-b942-a6489871fa38'::uuid, 'AL-000691', 'RL-000032', 'Web Developer', 'web developer', NULL::uuid, 'VERIFIED'),
        ('e490ff14-f17e-5652-80e0-c857e1b58622'::uuid, 'AL-000737', 'RL-000033', 'Scrum Master', 'scrum master', NULL::uuid, 'VERIFIED'),
        ('6964256b-f6f4-5d5a-83c0-4ef4a3457c4d'::uuid, 'AL-000750', 'RL-000034', 'Data Analyst', 'data analyst', NULL::uuid, 'VERIFIED'),
        ('424c579c-3177-5d21-a098-c2ed658faae9'::uuid, 'AL-000757', 'RL-000034', 'Data Engineer', 'data engineer', NULL::uuid, 'VERIFIED'),
        ('ae9239c1-492b-50ff-a6b6-26ddefe1d080'::uuid, 'AL-001629', 'RL-000014', 'project coordinator', 'project coordinator', NULL::uuid, 'VERIFIED'),
        ('8bd0508d-0c67-5df3-bf45-15e6c85f96c4'::uuid, 'AL-001633', 'RL-000015', 'web developers', 'web developers', NULL::uuid, 'VERIFIED'),
        ('0475e192-96cf-572a-9d28-cda97b5c872f'::uuid, 'AL-001640', 'RL-000016', 'HR officer', 'hr officer', NULL::uuid, 'VERIFIED'),
        ('e0feca27-bdcf-5412-9ead-c13c2e38c8e9'::uuid, 'AL-001685', 'RL-000018', 'HR manager', 'hr manager', NULL::uuid, 'VERIFIED'),
        ('c93aca01-1a24-5dd9-898f-17231307b9b1'::uuid, 'AL-001694', 'RL-000037', 'frontend developer', 'frontend developer', NULL::uuid, 'VERIFIED'),
        ('e7151463-0a48-5b77-becc-f6aa95f61fce'::uuid, 'AL-001703', 'RL-000039', 'devops engineer', 'devops engineer', NULL::uuid, 'VERIFIED'),
        ('984417fd-ceca-51fa-bf02-0f5beaa32528'::uuid, 'AL-001710', 'RL-000041', 'database administrator', 'database administrator', NULL::uuid, 'VERIFIED'),
        ('e3b3b96f-2729-5ba0-96ab-037edadf0eed'::uuid, 'AL-001717', 'RL-000043', 'network engineer', 'network engineer', NULL::uuid, 'VERIFIED'),
        ('7b251637-e325-5ff1-a35c-3a8002247500'::uuid, 'AL-001719', 'RL-000044', 'QA automation engineer', 'qa automation engineer', NULL::uuid, 'VERIFIED'),
        ('b817a3a3-87a5-5794-b4dc-e7c7a3021ee4'::uuid, 'AL-001735', 'RL-000051', 'HR business partner', 'hr business partner', NULL::uuid, 'VERIFIED'),
        ('d2794dcd-a86b-5f7b-9349-6cfec3d52211'::uuid, 'AL-001739', 'RL-000052', 'HR generalist', 'hr generalist', NULL::uuid, 'VERIFIED'),
        ('84915756-2b6b-52e0-86ca-9257c5c591f5'::uuid, 'AL-001745', 'RL-000055', 'learning and development specialist', 'learning and development specialist', NULL::uuid, 'VERIFIED'),
        ('2bbd2e87-aaa1-5963-b98c-e88df3923dc2'::uuid, 'AL-001778', 'RL-000068', 'procurement officer', 'procurement officer', NULL::uuid, 'VERIFIED'),
        ('eb930ec6-9aea-5d48-864a-90aa37d4fd2e'::uuid, 'AL-001782', 'RL-000036', 'backend developer', 'backend developer', NULL::uuid, 'VERIFIED'),
        ('429a6f47-d8e6-5689-9ec5-bb9658d0b858'::uuid, 'AL-001783', 'RL-000072', 'Site Reliability Engineer', 'site reliability engineer', NULL::uuid, 'VERIFIED'),
        ('fe1c450b-4264-57eb-89cb-de35a9d13caa'::uuid, 'AL-001786', 'RL-000074', 'Software Support Engineer', 'software support engineer', NULL::uuid, 'VERIFIED'),
        ('f9e7c282-7be7-5c68-b198-6c85d5855bfc'::uuid, 'AL-001788', 'RL-000075', 'Integration Engineer', 'integration engineer', NULL::uuid, 'VERIFIED'),
        ('fa206001-839c-5db7-b19a-bcf410e92329'::uuid, 'AL-001793', 'RL-000077', 'Talent Acquisition Specialist', 'talent acquisition specialist', NULL::uuid, 'VERIFIED'),
        ('c7a316c9-4c87-57c2-ac39-004b175344d1'::uuid, 'AL-001797', 'RL-000078', 'human resources officer', 'human resources officer', NULL::uuid, 'VERIFIED'),
        ('fda6a17c-c47a-59b0-8846-b331f2707864'::uuid, 'AL-001798', 'RL-000079', 'human resources manager', 'human resources manager', NULL::uuid, 'VERIFIED'),
        ('c8a03c58-f14e-5f7f-9b0b-eb1add382d76'::uuid, 'AL-001800', 'RL-000080', 'Compensation and Benefits Analyst', 'compensation and benefits analyst', NULL::uuid, 'VERIFIED'),
        ('623921ab-bd09-584b-afc2-799b572b03c1'::uuid, 'AL-001803', 'RL-000081', 'Learning and Development Officer', 'learning and development officer', NULL::uuid, 'VERIFIED'),
        ('00768e42-a261-564f-8fd6-f926d8b018a9'::uuid, 'AL-001806', 'RL-000082', 'HRIS Analyst', 'hris analyst', NULL::uuid, 'VERIFIED'),
        ('a230af14-d750-5ff1-abb3-300b2f19404d'::uuid, 'AL-001809', 'RL-000083', 'Organizational Development Specialist', 'organizational development specialist', NULL::uuid, 'VERIFIED'),
        ('7299f86b-8e2d-51ef-a462-e464cc3ea771'::uuid, 'AL-001812', 'RL-000084', 'People Analytics Analyst', 'people analytics analyst', NULL::uuid, 'VERIFIED'),
        ('d8b44604-bf45-58d2-95cc-05461f517dd5'::uuid, 'AL-001814', 'RL-000085', 'Sales Executive', 'sales executive', NULL::uuid, 'VERIFIED'),
        ('fa1daee2-b012-51d8-9726-5e08229aa2a9'::uuid, 'AL-001817', 'RL-000086', 'Management Accountant', 'management accountant', NULL::uuid, 'VERIFIED'),
        ('4e760d15-10d7-5b59-b543-ff0130dcd4f8'::uuid, 'AL-001820', 'RL-000087', 'Financial Accountant', 'financial accountant', NULL::uuid, 'VERIFIED'),
        ('bbcf670d-6ce4-5072-9064-0fb3d4919f45'::uuid, 'AL-001823', 'RL-000088', 'Supply Chain Analyst', 'supply chain analyst', NULL::uuid, 'VERIFIED'),
        ('ce761353-40da-5d06-9b22-0379bb6a19a9'::uuid, 'AL-001827', 'RL-000090', 'Logistics Coordinator', 'logistics coordinator', NULL::uuid, 'VERIFIED'),
        ('e4443737-cc57-599b-84c3-dab1ff1af607'::uuid, 'AL-001830', 'RL-000092', 'Product Owner', 'product owner', NULL::uuid, 'VERIFIED'),
        ('18210cfe-28fa-5baa-bb5e-d2e6f1d72bb8'::uuid, 'AL-001832', 'RL-000093', 'Account Manager', 'account manager', NULL::uuid, 'VERIFIED'),
        ('18a6f586-9130-57e3-b95c-c4ff50d1678b'::uuid, 'AL-001839', 'RL-000007', 'Cloud Engineer', 'cloud engineer', NULL::uuid, 'VERIFIED'),
        ('9ac6f9da-75af-5f63-a2f9-4d5a4f29ce8c'::uuid, 'AL-001842', 'RL-000006', 'Data Scientist', 'data scientist', NULL::uuid, 'VERIFIED'),
        ('bee34f17-18a9-5ded-8dbb-19fd01b0ac46'::uuid, 'AL-001844', 'RL-000011', 'Marketing Manager', 'marketing manager', NULL::uuid, 'VERIFIED'),
        ('27f57c71-ac88-5c1f-8c54-4db56f064d8c'::uuid, 'AL-001846', 'RL-000014', 'Project Manager', 'project manager', NULL::uuid, 'VERIFIED')
    )
    SELECT count(*) INTO v_cnt
    FROM ssks.role_aliases ra
    JOIN expected_rl_deletes e
      ON e.alias_id = ra.alias_id
     AND ra.role_id = e.role_id
     AND ra.alias_text = e.alias_text
     AND ra.normalized_alias = e.normalized_alias
     AND ra.source_id IS NULL
     AND ra.verification_status = e.verification_status;
    IF v_cnt <> 55 THEN
        RAISE EXCEPTION 'Aborting sync: expected 55 matching role_aliases DELETE rows, found %', v_cnt;
    END IF;
END $$;

-- Step 1: Insert parent knowledge source SRC-SSKS_CURATION (deterministic UUIDv5) before referencing aliases.
DO $$
DECLARE
    v_rows integer;
BEGIN
    INSERT INTO ssks.knowledge_sources (source_id, source_code, source_name, source_version, last_synced_at)
    VALUES (
        'c77d3f89-c870-552e-8dc4-186309a1b203'::uuid,
        'SSKS_CURATION',
        'SSKS Taxonomy Audit & Remediation',
        '1.0',
        NULL
    )
    ON CONFLICT (source_id) DO NOTHING;

    GET DIAGNOSTICS v_rows = ROW_COUNT;
    IF v_rows <> 1 THEN
        RAISE EXCEPTION 'Expected 1 inserted knowledge_sources row, got %', v_rows;
    END IF;
END $$;

-- Step 2: Repoint 15 erroneous VERIFIED skill aliases to their correct active canonical skill_ids (preserving alias_id UUIDs).
DO $$
DECLARE
    v_rows integer;
BEGIN
    WITH updates(alias_id, legacy_id, old_skill_id, new_skill_id, alias_text, normalized_alias, new_source_id) AS (
        VALUES
        ('35ded524-9dd1-5e22-97be-f3674a58933b'::uuid, 'AL-001885', 'SK-000062', 'SK-001208', '.NET', '.net', 'c77d3f89-c870-552e-8dc4-186309a1b203'::uuid),
        ('addf9aee-a43b-5e91-b743-a3205c6aba4f'::uuid, 'AL-001886', 'SK-000062', 'SK-001451', 'Visual Studio .NET', 'visual studio .net', 'c77d3f89-c870-552e-8dc4-186309a1b203'::uuid),
        ('5bf7d3e1-67c8-5017-a78a-a98a45ca9f9a'::uuid, 'AL-001887', 'SK-000062', 'SK-001219', 'Visual Studio', 'visual studio', 'c77d3f89-c870-552e-8dc4-186309a1b203'::uuid),
        ('5cf3e6e0-60bc-5791-9a9a-42347eb66dbe'::uuid, 'AL-001967', 'SK-000075', 'SK-000862', 'MS Excel', 'ms excel', 'c77d3f89-c870-552e-8dc4-186309a1b203'::uuid),
        ('7c295dc2-10ea-5a88-b933-c4b8ce126258'::uuid, 'AL-001971', 'SK-000075', 'SK-001036', 'Lotus 1-2-3', 'lotus 1-2-3', 'c77d3f89-c870-552e-8dc4-186309a1b203'::uuid),
        ('aaa2d2c1-ebb4-5f72-b786-87809a16ecea'::uuid, 'AL-001978', 'SK-000075', 'SK-000862', 'Microsoft Office Excel', 'microsoft office excel', 'c77d3f89-c870-552e-8dc4-186309a1b203'::uuid),
        ('3561d1f3-062a-598b-ad96-4fa60d55d701'::uuid, 'AL-002164', 'SK-000100', 'SK-000865', 'Microsoft Office PowerPoint', 'microsoft office powerpoint', 'c77d3f89-c870-552e-8dc4-186309a1b203'::uuid),
        ('ecac3b6d-e571-56ac-b654-439b33cdbe3a'::uuid, 'AL-003265', 'SK-000370', 'SK-000124', 'data analysis', 'data analysis', 'c77d3f89-c870-552e-8dc4-186309a1b203'::uuid),
        ('d24a3e14-851c-5db5-916b-dc4e973836b8'::uuid, 'AL-003334', 'SK-000378', 'SK-000875', 'Microsoft Office Word', 'microsoft office word', 'c77d3f89-c870-552e-8dc4-186309a1b203'::uuid),
        ('34aba231-cc88-5164-8b02-d33353b3c669'::uuid, 'AL-003728', 'SK-000461', 'SK-001656', 'XPath', 'xpath', 'c77d3f89-c870-552e-8dc4-186309a1b203'::uuid),
        ('b3636f35-229f-54aa-b258-9878f4e2f7ac'::uuid, 'AL-003947', 'SK-000499', 'SK-001616', 'Adaptive Server Enterprise', 'adaptive server enterprise', 'c77d3f89-c870-552e-8dc4-186309a1b203'::uuid),
        ('54ccefca-539f-5efa-a88b-b1427172f018'::uuid, 'AL-003958', 'SK-000499', 'SK-000893', 'Peoplesoft', 'peoplesoft', 'c77d3f89-c870-552e-8dc4-186309a1b203'::uuid),
        ('adcdf289-0192-561d-8c50-2b0cbbed7725'::uuid, 'AL-003971', 'SK-000499', 'SK-000919', 'SQL', 'sql', 'c77d3f89-c870-552e-8dc4-186309a1b203'::uuid),
        ('57792a7d-e081-5231-993f-cfed14093500'::uuid, 'AL-004196', 'SK-000549', 'SK-000029', 'Agile', 'agile', 'c77d3f89-c870-552e-8dc4-186309a1b203'::uuid),
        ('0e4761e6-2cdc-53e0-83bc-84faca06e60e'::uuid, 'AL-004229', 'SK-000557', 'SK-001703', 'Extensible Stylesheet Language', 'extensible stylesheet language', 'c77d3f89-c870-552e-8dc4-186309a1b203'::uuid)
    )
    UPDATE ssks.skill_aliases AS sa
    SET
        skill_id = u.new_skill_id,
        source_id = u.new_source_id
    FROM updates AS u
    WHERE sa.alias_id = u.alias_id
      AND sa.skill_id = u.old_skill_id
      AND sa.alias_text = u.alias_text
      AND sa.normalized_alias = u.normalized_alias
      AND sa.source_id IS NULL
      AND sa.verification_status = 'VERIFIED';

    GET DIAGNOSTICS v_rows = ROW_COUNT;
    IF v_rows <> 15 THEN
        RAISE EXCEPTION 'Expected 15 updated skill_aliases rows, got %', v_rows;
    END IF;
END $$;

-- Step 3: Delete 39 explicitly identified incorrect / cross-skill colliding / redundant skill_aliases rows.
DO $$
DECLARE
    v_rows integer;
BEGIN
    WITH targets(alias_id, legacy_id, skill_id, alias_text, normalized_alias, source_id, verification_status) AS (
        VALUES
        ('09bdd001-ca2e-51a0-bbdf-3e77e744d7b9'::uuid, 'AL-000837', 'SK-000036', 'Ruby', 'ruby', NULL::uuid, 'VERIFIED'),
        ('46e0cc53-1d7d-5872-9de9-bbfec8b3f541'::uuid, 'AL-000924', 'SK-000125', 'Prolog', 'prolog', NULL::uuid, 'VERIFIED'),
        ('ced8d3fa-cf10-5d85-98e8-4701e09001e0'::uuid, 'AL-001081', 'SK-000284', 'Puppet', 'puppet', NULL::uuid, 'VERIFIED'),
        ('8a5b759b-7cd7-5e94-bb6c-069fcf950b66'::uuid, 'AL-001348', 'SK-000555', 'cloud security and compliance', 'cloud security and compliance', NULL::uuid, 'VERIFIED'),
        ('e7af12d2-5c19-53ae-9431-4384ec500b0f'::uuid, 'AL-001440', 'SK-000647', 'Apache Hadoop', 'apache hadoop', NULL::uuid, 'VERIFIED'),
        ('649f3310-104b-56fd-b1e8-cf98d52432ed'::uuid, 'AL-001455', 'SK-000662', 'Pascal', 'pascal', NULL::uuid, 'VERIFIED'),
        ('4fcbad53-68aa-5f43-ba20-d21f7a38abe8'::uuid, 'AL-001765', 'SK-000025', 'employment law', 'employment law', NULL::uuid, 'VERIFIED'),
        ('3e6ca5f5-5663-559a-8116-7a242c3e3867'::uuid, 'AL-001793', 'SK-000033', 'sales strategies', 'sales strategies', NULL::uuid, 'VERIFIED'),
        ('d16fe746-af85-57ec-836b-e9c5ac4f6804'::uuid, 'AL-001896', 'SK-000064', 'business analytics', 'business analytics', NULL::uuid, 'VERIFIED'),
        ('db161aa8-8a62-5d99-87f7-a891b717e498'::uuid, 'AL-001958', 'SK-000075', 'Google Sheets', 'google sheets', NULL::uuid, 'VERIFIED'),
        ('6841db70-edaf-54b3-a305-dcd46339ce85'::uuid, 'AL-002033', 'SK-000088', 'plan events', 'plan events', NULL::uuid, 'VERIFIED'),
        ('c2737e53-c457-500a-aad0-3ef581f45217'::uuid, 'AL-002149', 'SK-000100', 'Google Slides', 'google slides', NULL::uuid, 'VERIFIED'),
        ('4190ed6e-00a5-5e30-a409-02f40cb44e0c'::uuid, 'AL-002347', 'SK-000144', 'supervise staff', 'supervise staff', NULL::uuid, 'VERIFIED'),
        ('0e1befe4-0d08-592a-856b-0de05656e770'::uuid, 'AL-002441', 'SK-000165', 'Mocha', 'mocha', NULL::uuid, 'VERIFIED'),
        ('40770e35-45f1-5a0f-8962-9fac15ed28be'::uuid, 'AL-002519', 'SK-000181', 'Smalltalk', 'smalltalk', NULL::uuid, 'VERIFIED'),
        ('33144bee-fba2-5211-85f9-2b350b4d50c7'::uuid, 'AL-002808', 'SK-000249', 'process data', 'process data', NULL::uuid, 'VERIFIED'),
        ('d3be3655-ece9-5812-b8c9-3256338a6c5c'::uuid, 'AL-003005', 'SK-000300', 'Hybrid model', 'hybrid model', NULL::uuid, 'VERIFIED'),
        ('58ddac2e-2750-5e82-9a96-64d742ea72a3'::uuid, 'AL-003053', 'SK-000317', 'Eclipse', 'eclipse', NULL::uuid, 'VERIFIED'),
        ('688db00d-174b-5f79-8f3d-743d4b5624de'::uuid, 'AL-003055', 'SK-000317', 'Eclipse IDE', 'eclipse ide', NULL::uuid, 'VERIFIED'),
        ('39b0119e-8f77-59f5-9745-72fa24144386'::uuid, 'AL-003144', 'SK-000345', 'Selenium', 'selenium', NULL::uuid, 'VERIFIED'),
        ('9d7f7612-e17a-5297-88b2-0bdff2a0ec6c'::uuid, 'AL-003271', 'SK-000370', 'big data', 'big data', NULL::uuid, 'VERIFIED'),
        ('610e611b-e9b1-5231-84be-6a2cb2acd17f'::uuid, 'AL-003272', 'SK-000370', 'metadata', 'metadata', NULL::uuid, 'VERIFIED'),
        ('1c018173-fc20-5650-a32b-988f2ff9b3a5'::uuid, 'AL-003314', 'SK-000378', 'Google Docs', 'google docs', NULL::uuid, 'VERIFIED'),
        ('30575f84-3bd9-5941-9cd0-f25a8b7a6fb4'::uuid, 'AL-003393', 'SK-000394', 'market analysis', 'market analysis', NULL::uuid, 'VERIFIED'),
        ('34422450-6c07-5c9f-9203-88ac581181fc'::uuid, 'AL-003676', 'SK-000448', 'SPARQL', 'sparql', NULL::uuid, 'VERIFIED'),
        ('0f66815b-180d-58b7-81bd-0c5672c86e58'::uuid, 'AL-003752', 'SK-000463', 'NOC', 'noc', NULL::uuid, 'VERIFIED'),
        ('fe3c2f00-2cd1-5969-a2b9-a92fa376a9d0'::uuid, 'AL-003767', 'SK-000463', 'git', 'git', NULL::uuid, 'VERIFIED'),
        ('82217e0b-3bd5-561d-bb42-2d03ddb61094'::uuid, 'AL-003839', 'SK-000476', 'active listening', 'active listening', NULL::uuid, 'VERIFIED'),
        ('0a7fa786-fcbc-5a79-9f68-100a575d8590'::uuid, 'AL-004016', 'SK-000509', 'market research', 'market research', NULL::uuid, 'VERIFIED'),
        ('a713b9bb-4147-53ad-8b99-90c946d343ef'::uuid, 'AL-004167', 'SK-000540', 'SAP ERP', 'sap erp', NULL::uuid, 'VERIFIED'),
        ('dcacd5d4-1d78-5e63-aca7-d909621c469e'::uuid, 'AL-004192', 'SK-000548', 'Swift', 'swift', NULL::uuid, 'VERIFIED'),
        ('6fc11f41-99c2-5d99-90c9-fe9df3fa2935'::uuid, 'AL-004231', 'SK-000557', 'CSS', 'css', NULL::uuid, 'VERIFIED'),
        ('0cafecf0-be7a-5aaa-b6f1-98edb3eaa33b'::uuid, 'AL-004386', 'SK-000591', 'Python', 'python', NULL::uuid, 'VERIFIED'),
        ('aa9066bd-9f46-582a-895d-f1867578a4c7'::uuid, 'AL-004613', 'SK-000639', 'Cobol', 'cobol', NULL::uuid, 'VERIFIED'),
        ('02c9feb3-528f-5b69-bdff-13d043024b7c'::uuid, 'AL-004817', 'SK-000691', 'Jenkins CI', 'jenkins ci', NULL::uuid, 'VERIFIED'),
        ('434a6de0-d436-5973-83b1-ecb447c40cc3'::uuid, 'AL-004995', 'SK-001881', 'MERN stack', 'mern stack', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('e30eb3be-50c0-5d7e-b4b2-a068756068e1'::uuid, 'AL-004997', 'SK-001882', 'MEAN stack', 'mean stack', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('3c7be198-f824-5ed9-b284-e1c4fcc297e8'::uuid, 'AL-004999', 'SK-001883', 'PERN stack', 'pern stack', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('67380add-983e-5159-8242-f3314863a48b'::uuid, 'AL-005001', 'SK-001884', 'MEVN stack', 'mevn stack', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED')
    )
    DELETE FROM ssks.skill_aliases AS sa
    USING targets AS t
    WHERE sa.alias_id = t.alias_id
      AND sa.skill_id = t.skill_id
      AND sa.alias_text = t.alias_text
      AND sa.normalized_alias = t.normalized_alias
      AND sa.source_id IS NOT DISTINCT FROM t.source_id
      AND sa.verification_status = t.verification_status;

    GET DIAGNOSTICS v_rows = ROW_COUNT;
    IF v_rows <> 39 THEN
        RAISE EXCEPTION 'Expected 39 deleted skill_aliases rows, got %', v_rows;
    END IF;
END $$;

-- Step 4: Insert 44 missing high-frequency VERIFIED skill aliases (AL-005005 through AL-005048 deterministic UUIDv5).
DO $$
DECLARE
    v_rows integer;
BEGIN
    INSERT INTO ssks.skill_aliases (alias_id, skill_id, alias_text, normalized_alias, source_id, verification_status)
    SELECT v.alias_id, v.skill_id, v.alias_text, v.normalized_alias, v.source_id, v.verification_status
    FROM (
        VALUES
        ('4b69ceb3-2aad-5d8f-bc44-5ca21d6c9b98'::uuid, 'AL-005005', 'SK-000790', 'AWS', 'aws', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('2378532c-b808-5636-bebc-82b9ca9ea1d3'::uuid, 'AL-005006', 'SK-000790', 'Amazon Web Services', 'amazon web services', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('0131060b-5046-5f5d-a0ed-b136b1c2924f'::uuid, 'AL-005007', 'SK-001444', 'k8s', 'k8s', 'c77d3f89-c870-552e-8dc4-186309a1b203'::uuid, 'VERIFIED'),
        ('59e3b5ad-8aed-5061-b817-72c15960a50a'::uuid, 'AL-005008', 'SK-001190', 'golang', 'golang', 'c77d3f89-c870-552e-8dc4-186309a1b203'::uuid, 'VERIFIED'),
        ('ee0e5de8-2a0b-56cc-a3cc-de879f49eaa0'::uuid, 'AL-005009', 'SK-001222', 'NodeJS', 'nodejs', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('02c4dc39-634d-59cc-a57c-1a140c98cba3'::uuid, 'AL-005010', 'SK-001222', 'Node JS', 'node js', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('50bdcb43-fa98-5bdc-8fc4-0b9a39a0a258'::uuid, 'AL-005011', 'SK-001649', 'Vue', 'vue', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('c5314f63-4e11-5397-8f09-06213740ff05'::uuid, 'AL-005012', 'SK-001649', 'VueJS', 'vuejs', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('596234a9-8813-5532-b1bc-7ae02a56075c'::uuid, 'AL-005013', 'SK-000836', 'HTML', 'html', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('586c4221-742b-5228-8ccc-d93fe585563d'::uuid, 'AL-005014', 'SK-001608', 'Redux', 'redux', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('2705b86e-4465-5876-ad91-346e05cea52a'::uuid, 'AL-005015', 'SK-001614', 'REST API', 'rest api', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('15c139f1-d368-5e0e-8088-774250c6b9d6'::uuid, 'AL-005016', 'SK-001614', 'REST APIs', 'rest apis', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('54a6a1b5-4338-5ca7-8009-e89e1f320eac'::uuid, 'AL-005017', 'SK-000860', 'Azure', 'azure', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('e9731893-1630-55f8-be6f-647821135167'::uuid, 'AL-005018', 'SK-000860', 'Microsoft Azure', 'microsoft azure', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('cc9635e9-44a4-53d8-99d6-54e6dec9e41b'::uuid, 'AL-005019', 'SK-001541', 'GCP', 'gcp', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('2b3110df-440f-50c4-824b-97c3b5a4c1e7'::uuid, 'AL-005020', 'SK-001541', 'Google Cloud', 'google cloud', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('0ce93f09-5839-5342-b343-82d47ad7a45b'::uuid, 'AL-005021', 'SK-001541', 'Google Cloud Platform', 'google cloud platform', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('e9e85b58-0005-51f7-b1e9-4ec29e82e7e0'::uuid, 'AL-005022', 'SK-001215', 'Power BI', 'power bi', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('d3fa169f-f5fd-5466-993a-4059ac8a07ca'::uuid, 'AL-005023', 'SK-001215', 'PowerBI', 'powerbi', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('2442c5f0-0458-5178-b1f6-8eecb2aae741'::uuid, 'AL-005024', 'SK-000865', 'PowerPoint', 'powerpoint', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('e68a23a2-688c-517d-8e9c-e0d7a7cfad5d'::uuid, 'AL-005025', 'SK-000865', 'MS PowerPoint', 'ms powerpoint', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('34d950fc-7551-5421-8d71-63e919a1f987'::uuid, 'AL-005026', 'SK-000862', 'Excel', 'excel', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('4586ddfe-2a44-518e-9b25-b6c6074803c9'::uuid, 'AL-005027', 'SK-000875', 'MS Word', 'ms word', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('566921a9-5671-5b1c-aafb-2c99a465ba79'::uuid, 'AL-005028', 'SK-000257', 'OOP', 'oop', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('c702ad81-1567-55d6-ac9a-6203c8fea063'::uuid, 'AL-005029', 'SK-000257', 'object-oriented programming', 'object-oriented programming', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('160d770d-0608-5103-a39a-e823ee4e3d9e'::uuid, 'AL-005030', 'SK-000257', 'object oriented programming', 'object oriented programming', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('10efbdf7-9f4d-5c9b-8a54-2c751cd85140'::uuid, 'AL-005031', 'SK-001244', 'UML', 'uml', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('05d80f21-3e04-5de8-98ed-b375f3acad31'::uuid, 'AL-005032', 'SK-001573', 'microservices', 'microservices', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('29bb6453-a442-53a9-bd21-0bf752368067'::uuid, 'AL-005033', 'SK-001540', 'Android', 'android', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('6303892d-9c64-52e8-9ced-1214392cbac3'::uuid, 'AL-005034', 'SK-000844', 'QuickBooks', 'quickbooks', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('3251db89-0132-5441-9e4f-2694e8b4d0f3'::uuid, 'AL-005035', 'SK-000909', 'SAP', 'sap', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('580d531f-0a97-5c9e-be14-4b248607cf7e'::uuid, 'AL-005036', 'SK-000718', 'UI design', 'ui design', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('dd376049-1588-59a0-be32-0289a7d3043a'::uuid, 'AL-005037', 'SK-000354', 'unit testing', 'unit testing', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('81469e73-915b-5338-9917-17ce720aca37'::uuid, 'AL-005038', 'SK-000722', 'communication', 'communication', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('11cbb33d-4a13-5d4d-a6f7-82c25609a613'::uuid, 'AL-005039', 'SK-000722', 'communication skills', 'communication skills', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('c974b7d9-cf52-52b6-835d-6d866ce91c43'::uuid, 'AL-005040', 'SK-000488', 'teamwork', 'teamwork', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('003e6195-f5c0-5a3a-a94c-cf6da4a83eba'::uuid, 'AL-005041', 'SK-000488', 'team work', 'team work', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('6ae450d3-656e-5247-a05d-9a89a353eb0c'::uuid, 'AL-005042', 'SK-000616', 'leadership', 'leadership', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('fa894cc5-c447-5547-bd75-85411e2c420a'::uuid, 'AL-005043', 'SK-000616', 'leadership skills', 'leadership skills', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('dfa4d99a-d2ec-576f-83ff-11ac0b38b167'::uuid, 'AL-005044', 'SK-000746', 'problem solving', 'problem solving', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('76f837a7-5b05-5cdc-a0d7-38ce73786924'::uuid, 'AL-005045', 'SK-000746', 'problem-solving', 'problem-solving', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('142a5914-daaf-57d8-810b-0ec3915d0774'::uuid, 'AL-005046', 'SK-000568', 'presentation skills', 'presentation skills', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('46bcf09b-082a-551c-801c-c6b4c5905320'::uuid, 'AL-005047', 'SK-000568', 'public speaking', 'public speaking', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED'),
        ('76806fe0-9394-5065-8e05-34b1be60faf1'::uuid, 'AL-005048', 'SK-000410', 'creativity', 'creativity', 'c89373b3-5d19-5389-abe7-8e56418158aa'::uuid, 'VERIFIED')
    ) AS v(alias_id, legacy_id, skill_id, alias_text, normalized_alias, source_id, verification_status)
    ON CONFLICT (alias_id) DO NOTHING;

    GET DIAGNOSTICS v_rows = ROW_COUNT;
    IF v_rows <> 44 THEN
        RAISE EXCEPTION 'Expected 44 inserted skill_aliases rows, got %', v_rows;
    END IF;
END $$;

-- Step 5: Delete 55 canonical-colliding role_aliases rows.
DO $$
DECLARE
    v_rows integer;
BEGIN
    WITH targets(alias_id, legacy_id, role_id, alias_text, normalized_alias, source_id, verification_status) AS (
        VALUES
        ('e2c22f8b-6c9e-5611-8fed-46a7a9c3b7c2'::uuid, 'AL-000048', 'RL-000020', 'Product Manager', 'product manager', NULL::uuid, 'VERIFIED'),
        ('aeb6ea10-b2d5-5a2a-af44-d81d248521e2'::uuid, 'AL-000073', 'RL-000022', 'Accounting Manager', 'accounting manager', NULL::uuid, 'VERIFIED'),
        ('791724db-a67c-5d44-9ae6-33c341e3487b'::uuid, 'AL-000186', 'RL-000024', 'Talent Acquisition Manager', 'talent acquisition manager', NULL::uuid, 'VERIFIED'),
        ('eeb5b1da-0356-5561-853f-94cc669a722c'::uuid, 'AL-000267', 'RL-000025', 'Recruitment Consultant', 'recruitment consultant', NULL::uuid, 'VERIFIED'),
        ('2f51c36a-61ee-5dad-8afe-fefda90f8ab3'::uuid, 'AL-000290', 'RL-000026', 'Business Analyst', 'business analyst', NULL::uuid, 'VERIFIED'),
        ('4ca1f36b-fe57-59ca-97cd-f65e0005b82d'::uuid, 'AL-000298', 'RL-000026', 'Business Systems Analyst', 'business systems analyst', NULL::uuid, 'VERIFIED'),
        ('57d224bc-2651-526b-bb99-ea1f552599fd'::uuid, 'AL-000318', 'RL-000026', 'Operations Analyst', 'operations analyst', NULL::uuid, 'VERIFIED'),
        ('4482ea51-805c-5c73-a37e-57cc8576380f'::uuid, 'AL-000340', 'RL-000027', 'Compensation Analyst', 'compensation analyst', NULL::uuid, 'VERIFIED'),
        ('8d9af7b4-a55a-5a88-978a-29b0dec09741'::uuid, 'AL-000356', 'RL-000027', 'Payroll Specialist', 'payroll specialist', NULL::uuid, 'VERIFIED'),
        ('82e79d7f-6a5d-5f39-bf9f-e0bb9c1f3dea'::uuid, 'AL-000403', 'RL-000028', 'Cybersecurity Analyst', 'cybersecurity analyst', NULL::uuid, 'VERIFIED'),
        ('90455953-1fe8-5a93-8bce-157b94d696b0'::uuid, 'AL-000524', 'RL-000030', 'Embedded Systems Software Developer', 'embedded systems software developer', NULL::uuid, 'VERIFIED'),
        ('f73bd28e-3cd8-55d1-921f-02130252db28'::uuid, 'AL-000541', 'RL-000030', 'Mobile Application Developer', 'mobile application developer', NULL::uuid, 'VERIFIED'),
        ('6486ff31-16c5-5087-badb-7d4f700b8595'::uuid, 'AL-000556', 'RL-000030', 'Software Architect', 'software architect', NULL::uuid, 'VERIFIED'),
        ('c484a818-9aa7-57c4-a2ae-94cd44b3d7d1'::uuid, 'AL-000628', 'RL-000031', 'Software Tester', 'software tester', NULL::uuid, 'VERIFIED'),
        ('35740ac1-a771-5942-a4d7-35109fed8d39'::uuid, 'AL-000642', 'RL-000031', 'Technical Support Engineer', 'technical support engineer', NULL::uuid, 'VERIFIED'),
        ('4e433e4a-52a0-5323-b942-a6489871fa38'::uuid, 'AL-000691', 'RL-000032', 'Web Developer', 'web developer', NULL::uuid, 'VERIFIED'),
        ('e490ff14-f17e-5652-80e0-c857e1b58622'::uuid, 'AL-000737', 'RL-000033', 'Scrum Master', 'scrum master', NULL::uuid, 'VERIFIED'),
        ('6964256b-f6f4-5d5a-83c0-4ef4a3457c4d'::uuid, 'AL-000750', 'RL-000034', 'Data Analyst', 'data analyst', NULL::uuid, 'VERIFIED'),
        ('424c579c-3177-5d21-a098-c2ed658faae9'::uuid, 'AL-000757', 'RL-000034', 'Data Engineer', 'data engineer', NULL::uuid, 'VERIFIED'),
        ('ae9239c1-492b-50ff-a6b6-26ddefe1d080'::uuid, 'AL-001629', 'RL-000014', 'project coordinator', 'project coordinator', NULL::uuid, 'VERIFIED'),
        ('8bd0508d-0c67-5df3-bf45-15e6c85f96c4'::uuid, 'AL-001633', 'RL-000015', 'web developers', 'web developers', NULL::uuid, 'VERIFIED'),
        ('0475e192-96cf-572a-9d28-cda97b5c872f'::uuid, 'AL-001640', 'RL-000016', 'HR officer', 'hr officer', NULL::uuid, 'VERIFIED'),
        ('e0feca27-bdcf-5412-9ead-c13c2e38c8e9'::uuid, 'AL-001685', 'RL-000018', 'HR manager', 'hr manager', NULL::uuid, 'VERIFIED'),
        ('c93aca01-1a24-5dd9-898f-17231307b9b1'::uuid, 'AL-001694', 'RL-000037', 'frontend developer', 'frontend developer', NULL::uuid, 'VERIFIED'),
        ('e7151463-0a48-5b77-becc-f6aa95f61fce'::uuid, 'AL-001703', 'RL-000039', 'devops engineer', 'devops engineer', NULL::uuid, 'VERIFIED'),
        ('984417fd-ceca-51fa-bf02-0f5beaa32528'::uuid, 'AL-001710', 'RL-000041', 'database administrator', 'database administrator', NULL::uuid, 'VERIFIED'),
        ('e3b3b96f-2729-5ba0-96ab-037edadf0eed'::uuid, 'AL-001717', 'RL-000043', 'network engineer', 'network engineer', NULL::uuid, 'VERIFIED'),
        ('7b251637-e325-5ff1-a35c-3a8002247500'::uuid, 'AL-001719', 'RL-000044', 'QA automation engineer', 'qa automation engineer', NULL::uuid, 'VERIFIED'),
        ('b817a3a3-87a5-5794-b4dc-e7c7a3021ee4'::uuid, 'AL-001735', 'RL-000051', 'HR business partner', 'hr business partner', NULL::uuid, 'VERIFIED'),
        ('d2794dcd-a86b-5f7b-9349-6cfec3d52211'::uuid, 'AL-001739', 'RL-000052', 'HR generalist', 'hr generalist', NULL::uuid, 'VERIFIED'),
        ('84915756-2b6b-52e0-86ca-9257c5c591f5'::uuid, 'AL-001745', 'RL-000055', 'learning and development specialist', 'learning and development specialist', NULL::uuid, 'VERIFIED'),
        ('2bbd2e87-aaa1-5963-b98c-e88df3923dc2'::uuid, 'AL-001778', 'RL-000068', 'procurement officer', 'procurement officer', NULL::uuid, 'VERIFIED'),
        ('eb930ec6-9aea-5d48-864a-90aa37d4fd2e'::uuid, 'AL-001782', 'RL-000036', 'backend developer', 'backend developer', NULL::uuid, 'VERIFIED'),
        ('429a6f47-d8e6-5689-9ec5-bb9658d0b858'::uuid, 'AL-001783', 'RL-000072', 'Site Reliability Engineer', 'site reliability engineer', NULL::uuid, 'VERIFIED'),
        ('fe1c450b-4264-57eb-89cb-de35a9d13caa'::uuid, 'AL-001786', 'RL-000074', 'Software Support Engineer', 'software support engineer', NULL::uuid, 'VERIFIED'),
        ('f9e7c282-7be7-5c68-b198-6c85d5855bfc'::uuid, 'AL-001788', 'RL-000075', 'Integration Engineer', 'integration engineer', NULL::uuid, 'VERIFIED'),
        ('fa206001-839c-5db7-b19a-bcf410e92329'::uuid, 'AL-001793', 'RL-000077', 'Talent Acquisition Specialist', 'talent acquisition specialist', NULL::uuid, 'VERIFIED'),
        ('c7a316c9-4c87-57c2-ac39-004b175344d1'::uuid, 'AL-001797', 'RL-000078', 'human resources officer', 'human resources officer', NULL::uuid, 'VERIFIED'),
        ('fda6a17c-c47a-59b0-8846-b331f2707864'::uuid, 'AL-001798', 'RL-000079', 'human resources manager', 'human resources manager', NULL::uuid, 'VERIFIED'),
        ('c8a03c58-f14e-5f7f-9b0b-eb1add382d76'::uuid, 'AL-001800', 'RL-000080', 'Compensation and Benefits Analyst', 'compensation and benefits analyst', NULL::uuid, 'VERIFIED'),
        ('623921ab-bd09-584b-afc2-799b572b03c1'::uuid, 'AL-001803', 'RL-000081', 'Learning and Development Officer', 'learning and development officer', NULL::uuid, 'VERIFIED'),
        ('00768e42-a261-564f-8fd6-f926d8b018a9'::uuid, 'AL-001806', 'RL-000082', 'HRIS Analyst', 'hris analyst', NULL::uuid, 'VERIFIED'),
        ('a230af14-d750-5ff1-abb3-300b2f19404d'::uuid, 'AL-001809', 'RL-000083', 'Organizational Development Specialist', 'organizational development specialist', NULL::uuid, 'VERIFIED'),
        ('7299f86b-8e2d-51ef-a462-e464cc3ea771'::uuid, 'AL-001812', 'RL-000084', 'People Analytics Analyst', 'people analytics analyst', NULL::uuid, 'VERIFIED'),
        ('d8b44604-bf45-58d2-95cc-05461f517dd5'::uuid, 'AL-001814', 'RL-000085', 'Sales Executive', 'sales executive', NULL::uuid, 'VERIFIED'),
        ('fa1daee2-b012-51d8-9726-5e08229aa2a9'::uuid, 'AL-001817', 'RL-000086', 'Management Accountant', 'management accountant', NULL::uuid, 'VERIFIED'),
        ('4e760d15-10d7-5b59-b543-ff0130dcd4f8'::uuid, 'AL-001820', 'RL-000087', 'Financial Accountant', 'financial accountant', NULL::uuid, 'VERIFIED'),
        ('bbcf670d-6ce4-5072-9064-0fb3d4919f45'::uuid, 'AL-001823', 'RL-000088', 'Supply Chain Analyst', 'supply chain analyst', NULL::uuid, 'VERIFIED'),
        ('ce761353-40da-5d06-9b22-0379bb6a19a9'::uuid, 'AL-001827', 'RL-000090', 'Logistics Coordinator', 'logistics coordinator', NULL::uuid, 'VERIFIED'),
        ('e4443737-cc57-599b-84c3-dab1ff1af607'::uuid, 'AL-001830', 'RL-000092', 'Product Owner', 'product owner', NULL::uuid, 'VERIFIED'),
        ('18210cfe-28fa-5baa-bb5e-d2e6f1d72bb8'::uuid, 'AL-001832', 'RL-000093', 'Account Manager', 'account manager', NULL::uuid, 'VERIFIED'),
        ('18a6f586-9130-57e3-b95c-c4ff50d1678b'::uuid, 'AL-001839', 'RL-000007', 'Cloud Engineer', 'cloud engineer', NULL::uuid, 'VERIFIED'),
        ('9ac6f9da-75af-5f63-a2f9-4d5a4f29ce8c'::uuid, 'AL-001842', 'RL-000006', 'Data Scientist', 'data scientist', NULL::uuid, 'VERIFIED'),
        ('bee34f17-18a9-5ded-8dbb-19fd01b0ac46'::uuid, 'AL-001844', 'RL-000011', 'Marketing Manager', 'marketing manager', NULL::uuid, 'VERIFIED'),
        ('27f57c71-ac88-5c1f-8c54-4db56f064d8c'::uuid, 'AL-001846', 'RL-000014', 'Project Manager', 'project manager', NULL::uuid, 'VERIFIED')
    )
    DELETE FROM ssks.role_aliases AS ra
    USING targets AS t
    WHERE ra.alias_id = t.alias_id
      AND ra.role_id = t.role_id
      AND ra.alias_text = t.alias_text
      AND ra.normalized_alias = t.normalized_alias
      AND ra.source_id IS NULL
      AND ra.verification_status = t.verification_status;

    GET DIAGNOSTICS v_rows = ROW_COUNT;
    IF v_rows <> 55 THEN
        RAISE EXCEPTION 'Expected 55 deleted role_aliases rows, got %', v_rows;
    END IF;
END $$;

-- Guard 2: Post-mutation in-transaction integrity checks before committing.
DO $$
DECLARE
    v_cnt integer;
BEGIN
    SELECT count(*) INTO v_cnt FROM ssks.knowledge_sources;
    IF v_cnt <> 5 THEN
        RAISE EXCEPTION 'Post-sync invariant failed: expected 5 knowledge_sources, found %', v_cnt;
    END IF;

    SELECT count(*) INTO v_cnt FROM ssks.skill_aliases;
    IF v_cnt <> 3380 THEN
        RAISE EXCEPTION 'Post-sync invariant failed: expected 3380 skill_aliases, found %', v_cnt;
    END IF;

    SELECT count(*) INTO v_cnt FROM ssks.role_aliases;
    IF v_cnt <> 897 THEN
        RAISE EXCEPTION 'Post-sync invariant failed: expected 897 role_aliases, found %', v_cnt;
    END IF;

    SELECT count(*) INTO v_cnt
    FROM (
        SELECT normalized_alias
        FROM ssks.skill_aliases
        WHERE verification_status = 'VERIFIED'
        GROUP BY normalized_alias
        HAVING count(*) > 1
    ) dup;
    IF v_cnt <> 0 THEN
        RAISE EXCEPTION 'Post-sync invariant failed: found % duplicate VERIFIED normalized skill aliases', v_cnt;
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
    FROM ssks.skills s
    JOIN ssks.skill_aliases sa
      ON sa.normalized_alias = lower(trim(regexp_replace(s.preferred_name, '\s+', ' ', 'g')))
    WHERE sa.verification_status = 'VERIFIED';
    IF v_cnt <> 0 THEN
        RAISE EXCEPTION 'Post-sync invariant failed: found % canonical-vs-alias skill collisions', v_cnt;
    END IF;

    SELECT count(*) INTO v_cnt
    FROM ssks.roles r
    JOIN ssks.role_aliases ra
      ON ra.normalized_alias = lower(trim(regexp_replace(r.preferred_name, '\s+', ' ', 'g')))
    WHERE ra.verification_status = 'VERIFIED';
    IF v_cnt <> 0 THEN
        RAISE EXCEPTION 'Post-sync invariant failed: found % canonical-vs-alias role collisions', v_cnt;
    END IF;
END $$;

COMMIT;
