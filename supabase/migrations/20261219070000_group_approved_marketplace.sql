-- Add group-level moderation and ownership to marketplace listings.
-- Existing administrator-created listings remain approved and visible.
alter table public.marketplace_items
    add column if not exists seller_member_id bigint references public.members(id) on delete set null,
    add column if not exists group_id bigint references public.family_groups(id) on delete set null,
    add column if not exists approval_status text not null default 'approved',
    add column if not exists approved_by text,
    add column if not exists approved_at timestamptz;

do $$
begin
    if not exists (
        select 1 from pg_constraint
        where conname = 'marketplace_items_approval_status_check'
          and conrelid = 'public.marketplace_items'::regclass
    ) then
        alter table public.marketplace_items
            add constraint marketplace_items_approval_status_check
            check (approval_status in ('pending', 'approved', 'rejected'));
    end if;
end $$;

create index if not exists marketplace_items_group_approval_created_idx
    on public.marketplace_items (group_id, approval_status, created_at desc);

create index if not exists marketplace_items_seller_member_idx
    on public.marketplace_items (seller_member_id, created_at desc);
