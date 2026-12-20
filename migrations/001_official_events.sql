-- Official UC San Diego calendar events.
-- Run once in the Supabase SQL editor, before deploying the backend.
-- It is one transaction, so if any statement fails nothing is changed.

begin;

-- System account that owns imported events. It has no password and an address
-- that can't receive mail, so nobody can sign in as it. The ID must match
-- SYSTEM_USER_ID in official.py.
insert into auth.users (
    instance_id, id, aud, role, email, encrypted_password, email_confirmed_at,
    raw_app_meta_data, raw_user_meta_data, created_at, updated_at,
    confirmation_token, recovery_token, email_change, email_change_token_new
) values (
    '00000000-0000-0000-0000-000000000000',
    '0ff1c1a1-0000-4000-8000-000000000001',
    'authenticated', 'authenticated',
    'ucsd-calendar@herald.invalid', '', now(),
    '{"provider": "email", "providers": ["email"]}',
    '{"full_name": "UC San Diego Calendar"}',
    now(), now(),
    '', '', '', ''
) on conflict (id) do nothing;

alter table public.events
    add column if not exists source text not null default 'user',
    add column if not exists external_id text,
    add column if not exists is_official boolean not null default false;

-- Only the system account's rows can be official, even if someone writes to the
-- table directly with their own session instead of going through the API.
alter table public.events
    add constraint events_official_owner check (
        (source = 'user' and not is_official)
        or user_id::text = '0ff1c1a1-0000-4000-8000-000000000001'
    );

-- User events have a null external_id, and nulls never conflict with each other.
create unique index if not exists events_source_external_id_key
    on public.events (source, external_id);

commit;

-- Make the API see the new columns right away.
notify pgrst, 'reload schema';
