-- 06_neon_role_post_sync_validation.sql
-- Strictly read-only post-sync verification for selective role taxonomy remediation on Neon (schema ssks).
-- Every check must report status = 'PASS'.

WITH expected_updates(alias_id, new_role_id, alias_text) AS (
    VALUES
    ('21a2d6ac-af20-5500-97a1-483bba6452c6'::uuid, 'RL-000036', 'Back End Developer'),
    ('1b74b9ff-d736-5456-bbd5-b3e4b16af858'::uuid, 'RL-000036', 'Back End Engineer'),
    ('174c5c09-1138-5ded-bc49-b8d5aff3595e'::uuid, 'RL-000036', 'Back End Software Engineer'),
    ('84ba6945-d7f6-5ccb-bba3-d7e05d5e2b5d'::uuid, 'RL-000037', 'Front End Developer'),
    ('bfeb4045-8cd2-525c-9800-9d2a05b2d901'::uuid, 'RL-000037', 'Front End Engineer'),
    ('9ef7a7c2-7d16-5add-8a33-5e7add123abc'::uuid, 'RL-000037', 'Front End React Developer'),
    ('c3f874d0-5073-5c9a-8065-533439540f82'::uuid, 'RL-000037', 'Front End Software Engineer'),
    ('561390db-cb35-5f07-a2d0-4e1f6eb59094'::uuid, 'RL-000037', 'Front End Web Developer'),
    ('09f6fe58-6092-5377-b5b0-f85cb15107a0'::uuid, 'RL-000038', 'Full Stack Engineer'),
    ('33970b98-73c8-5499-b2ec-35d47de4d09c'::uuid, 'RL-000038', 'Full Stack Software Engineer'),
    ('72fe5ec8-420b-5aad-9d39-44ea77433284'::uuid, 'RL-000038', 'Full Stack Web Developer'),
    ('4f2e0a20-4fdb-5fb5-89ce-194f4400c342'::uuid, 'RL-000008', 'Embedded Software Engineer'),
    ('a6d051b5-4dd2-58b7-a080-e54815847214'::uuid, 'RL-000008', 'Embedded Engineer'),
    ('02accd74-c8c6-59de-abd2-e62c98d21a6a'::uuid, 'RL-000048', 'Cybersecurity Engineer'),
    ('5f71629b-30d8-56b3-a528-fa38ec8c93bc'::uuid, 'RL-000044', 'Test Automation Engineer'),
    ('6cbc16c5-3d14-5384-9d15-9ff1ee7037ec'::uuid, 'RL-000044', 'Automation Tester'),
    ('f0b048c7-b965-58dd-b897-61ec122edd6a'::uuid, 'RL-000044', 'Quality Assurance Automation Engineer (QA Automation Engineer)'),
    ('58e7aa72-cf5e-555b-ad2d-28a0ad56477f'::uuid, 'RL-000005', 'Extract Transform Load Developer'),
    ('7cbee865-b439-5319-89d7-6ed610d40b23'::uuid, 'RL-000075', 'Application Integration Engineer'),
    ('7b4fcd92-a314-572b-b65b-d77d4749ca82'::uuid, 'RL-000040', 'Mobile Device Developer'),
    ('8c4a4e82-1eec-5678-b508-7bf113a53a8f'::uuid, 'RL-000082', 'HRIS Analyst (Human Resources Information System Analyst)'),
    ('a3015b90-3a22-51c7-9145-c3343d26278d'::uuid, 'RL-000039', 'DevOps Engineer (Development Operations Engineer)'),
    ('d3364e94-3e47-55ab-962e-27c147f4355a'::uuid, 'RL-000039', 'DevOps Developer (Development and Operations Developer)'),
    ('a58ae0ad-213f-50c4-9a8c-48b8b916efdf'::uuid, 'RL-000047', 'AI Engineer (Artificial Intelligence Engineer)'),
    ('24bb8888-e8cb-543c-8c15-1e38ddaab632'::uuid, 'RL-000047', 'Artificial Intelligence Specialist (AI Specialist)'),
    ('7b287654-953f-5557-9285-bd482c65e53a'::uuid, 'RL-000047', 'AI Specialist (Artificial Intelligence Specialist)'),
    ('ec4d3530-48e7-51fb-bcd1-ea77076aa85e'::uuid, 'RL-000047', 'NLP Engineer (Natural Language Processing Engineer)'),
    ('a047d32f-1056-5b57-bd2b-cfe38a4cf293'::uuid, 'RL-000031', 'Software Quality Engineer (SQE)'),
    ('6bb38626-6d6c-51ea-97af-cb6364697523'::uuid, 'RL-000045', 'User Interface and User Experience Designer (UI/UX Designer)'),
    ('b4d02aff-5fbf-5c6c-8244-bf2c1d7edf9d'::uuid, 'RL-000051', 'HR Business Partner (Human Resources Business Partner)'),
    ('2513ee9b-8385-5df5-80e3-9a4cc30ccb34'::uuid, 'RL-000052', 'HR Generalist (Human Resources Generalist)'),
    ('7a7b8232-1ec0-5ef0-8c77-002ac6879e01'::uuid, 'RL-000037', 'UI Developer (User Interface Developer)')
),
expected_deletes(alias_id) AS (
    VALUES
    ('7c380a3f-dacb-50fb-8068-3130712c1cd3'::uuid),
    ('ce84acde-737a-5cf6-aed1-f15305f9390f'::uuid),
    ('71f3411e-2ee8-5848-bffc-4f9f12ed2e04'::uuid),
    ('42b8732a-78bc-5240-a112-4af9ee7c89c8'::uuid),
    ('2217a407-c5a0-5d69-893c-f930e98e6259'::uuid),
    ('6b4e120a-b687-57c1-8bc4-a166043c01a6'::uuid),
    ('13c7ec77-bc03-5c6a-a5e0-d8b9cb157d89'::uuid),
    ('bd97d003-9680-5a95-bacc-85fa865ee0e2'::uuid),
    ('ed534938-0a55-5822-acd1-3878d21dd780'::uuid),
    ('bfa654dd-ba15-527a-a0fd-69a761bd3206'::uuid),
    ('bb6e7854-b5be-5df1-a12b-1d01804de757'::uuid),
    ('a78437c1-2bb4-5521-8002-648f908b019c'::uuid),
    ('497e784d-fc67-5d3d-83d9-e9ce9eda9588'::uuid),
    ('14f3301d-d661-539d-83fe-dd55b2a43c17'::uuid),
    ('46d6c4ab-3c0e-52f1-883a-00c21b63e339'::uuid),
    ('738bd874-95c0-5c50-b7b6-8010745e09c6'::uuid),
    ('e1d49055-c84c-5963-a822-2eca8f2f7d78'::uuid),
    ('95921d02-7f5c-5efc-b3d5-fbe2df10219d'::uuid),
    ('8352a6ab-fb52-58c7-a035-a9830e9cda32'::uuid),
    ('63df68ee-0f62-5d5b-8a2e-5677075a729e'::uuid),
    ('cfba5c1b-516b-58ea-8122-5ed38bd019fa'::uuid)
),
expected_inserts(alias_id, role_id, alias_text, normalized_alias) AS (
    VALUES
    ('6ffb8684-5cfe-55f6-bd68-2497e5ee3aca'::uuid, 'RL-000047', 'NLP Engineer', 'nlp engineer'),
    ('5b47b87a-2e55-509f-be61-9a0e9821148f'::uuid, 'RL-000046', 'MLOps Engineer', 'mlops engineer'),
    ('bef93546-f40c-5e94-96bb-7482e6ba210d'::uuid, 'RL-000039', 'DevSecOps Engineer', 'devsecops engineer'),
    ('66d07105-4e8d-5a4c-bb55-05c8a00035ee'::uuid, 'RL-000048', 'Application Security Engineer', 'application security engineer'),
    ('a1407e16-516c-5b15-8b71-6de082612e5f'::uuid, 'RL-000048', 'AppSec Engineer', 'appsec engineer'),
    ('930556e5-881d-5655-b505-d6b1f4178bc3'::uuid, 'RL-000040', 'iOS Developer', 'ios developer'),
    ('fac8eaf1-83a5-58c6-9f2b-976c11e72b3e'::uuid, 'RL-000040', 'Android Developer', 'android developer'),
    ('407a82c0-b72e-5777-995d-3beb5f550bf2'::uuid, 'RL-000070', 'Solutions Architect', 'solutions architect'),
    ('b5ce19cb-77ee-5d10-b345-6c4ed5e1a1de'::uuid, 'RL-000028', 'SOC Analyst', 'soc analyst'),
    ('85266d87-25c3-5fe8-a8d7-933614af54d4'::uuid, 'RL-000028', 'Cybersecurity Specialist', 'cybersecurity specialist')
),
checks AS (
    SELECT '01_roles_count_unchanged' AS check_name, '94' AS expected,
           (SELECT count(*)::text FROM ssks.roles) AS actual,
           CASE WHEN (SELECT count(*) FROM ssks.roles) = 94 THEN 'PASS' ELSE 'FAIL' END AS status
    UNION ALL
    SELECT '02_role_external_ids_unchanged', '35',
           (SELECT count(*)::text FROM ssks.role_external_ids),
           CASE WHEN (SELECT count(*) FROM ssks.role_external_ids) = 35 THEN 'PASS' ELSE 'FAIL' END
    UNION ALL
    SELECT '03_role_aliases_count', '886',
           (SELECT count(*)::text FROM ssks.role_aliases),
           CASE WHEN (SELECT count(*) FROM ssks.role_aliases) = 886 THEN 'PASS' ELSE 'FAIL' END
    UNION ALL
    SELECT '04_role_domains_count', '94',
           (SELECT count(*)::text FROM ssks.role_domains),
           CASE WHEN (SELECT count(*) FROM ssks.role_domains) = 94 THEN 'PASS' ELSE 'FAIL' END
    UNION ALL
    SELECT '05_rl_000094_dom_it_present', '1',
           (SELECT count(*)::text FROM ssks.role_domains WHERE role_id = 'RL-000094' AND domain_id = 'DOM-IT'),
           CASE WHEN (SELECT count(*) FROM ssks.role_domains WHERE role_id = 'RL-000094' AND domain_id = 'DOM-IT') = 1 THEN 'PASS' ELSE 'FAIL' END
    UNION ALL
    SELECT '06_all_32_reassignments_verified', '32',
           (SELECT count(*)::text FROM ssks.role_aliases ra JOIN expected_updates e ON e.alias_id = ra.alias_id AND ra.role_id = e.new_role_id AND ra.source_id = 'c77d3f89-c870-552e-8dc4-186309a1b203'::uuid),
           CASE WHEN (SELECT count(*) FROM ssks.role_aliases ra JOIN expected_updates e ON e.alias_id = ra.alias_id AND ra.role_id = e.new_role_id AND ra.source_id = 'c77d3f89-c870-552e-8dc4-186309a1b203'::uuid) = 32 THEN 'PASS' ELSE 'FAIL' END
    UNION ALL
    SELECT '07_all_21_removals_absent', '0',
           (SELECT count(*)::text FROM ssks.role_aliases ra JOIN expected_deletes d ON d.alias_id = ra.alias_id),
           CASE WHEN (SELECT count(*) FROM ssks.role_aliases ra JOIN expected_deletes d ON d.alias_id = ra.alias_id) = 0 THEN 'PASS' ELSE 'FAIL' END
    UNION ALL
    SELECT '08_all_10_additions_present', '10',
           (SELECT count(*)::text FROM ssks.role_aliases ra JOIN expected_inserts i ON i.alias_id = ra.alias_id AND ra.role_id = i.role_id AND ra.normalized_alias = i.normalized_alias AND ra.source_id = 'c77d3f89-c870-552e-8dc4-186309a1b203'::uuid AND ra.verification_status = 'VERIFIED'),
           CASE WHEN (SELECT count(*) FROM ssks.role_aliases ra JOIN expected_inserts i ON i.alias_id = ra.alias_id AND ra.role_id = i.role_id AND ra.normalized_alias = i.normalized_alias AND ra.source_id = 'c77d3f89-c870-552e-8dc4-186309a1b203'::uuid AND ra.verification_status = 'VERIFIED') = 10 THEN 'PASS' ELSE 'FAIL' END
    UNION ALL
    SELECT '09_no_duplicate_verified_role_aliases', '0',
           (SELECT count(*)::text FROM (SELECT normalized_alias FROM ssks.role_aliases WHERE verification_status = 'VERIFIED' GROUP BY normalized_alias HAVING count(*) > 1) d),
           CASE WHEN (SELECT count(*) FROM (SELECT normalized_alias FROM ssks.role_aliases WHERE verification_status = 'VERIFIED' GROUP BY normalized_alias HAVING count(*) > 1) d) = 0 THEN 'PASS' ELSE 'FAIL' END
    UNION ALL
    SELECT '10_no_canonical_vs_alias_role_collisions', '0',
           (SELECT count(*)::text FROM ssks.roles r JOIN ssks.role_aliases ra ON ra.normalized_alias = lower(trim(regexp_replace(r.preferred_name, '\s+', ' ', 'g'))) WHERE ra.verification_status = 'VERIFIED'),
           CASE WHEN (SELECT count(*) FROM ssks.roles r JOIN ssks.role_aliases ra ON ra.normalized_alias = lower(trim(regexp_replace(r.preferred_name, '\s+', ' ', 'g'))) WHERE ra.verification_status = 'VERIFIED') = 0 THEN 'PASS' ELSE 'FAIL' END
    UNION ALL
    SELECT '11_no_inactive_or_missing_role_aliases', '0',
           (SELECT count(*)::text FROM ssks.role_aliases ra LEFT JOIN ssks.roles r ON r.role_id = ra.role_id WHERE r.role_id IS NULL OR r.status <> 'ACTIVE'),
           CASE WHEN (SELECT count(*) FROM ssks.role_aliases ra LEFT JOIN ssks.roles r ON r.role_id = ra.role_id WHERE r.role_id IS NULL OR r.status <> 'ACTIVE') = 0 THEN 'PASS' ELSE 'FAIL' END
    UNION ALL
    SELECT '12_unrelated_tables_untouched', '1847 / 3380 / 5 / 0',
           (SELECT count(*)::text FROM ssks.skills) || ' / ' || (SELECT count(*)::text FROM ssks.skill_aliases) || ' / ' || (SELECT count(*)::text FROM ssks.knowledge_sources) || ' / ' || (SELECT count(*)::text FROM ssks.candidate_entities),
           CASE WHEN (SELECT count(*) FROM ssks.skills) = 1847 AND (SELECT count(*) FROM ssks.skill_aliases) = 3380 AND (SELECT count(*) FROM ssks.knowledge_sources) = 5 AND (SELECT count(*) FROM ssks.candidate_entities) = 0 THEN 'PASS' ELSE 'FAIL' END
)
SELECT check_name, expected, actual, status FROM checks ORDER BY check_name;
