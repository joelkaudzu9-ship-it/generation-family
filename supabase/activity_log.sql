-- Run once in Supabase: SQL Editor -> New query -> paste -> Run.
-- Creates the table behind Admin > Activity.
create table if not exists activity_log (
    id          bigint generated always as identity primary key,
    created_at  timestamptz not null default now(),
    admin_name  text,
    action      text,
    target      text,
    detail      text
);
create index if not exists activity_log_created_at_idx on activity_log (created_at desc);
-- Only the website's server key can read or write it.
alter table activity_log enable row level security;
