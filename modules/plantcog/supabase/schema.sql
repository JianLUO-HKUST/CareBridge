-- 在 Supabase SQL Editor 里整段执行一次。
-- 服务端用 SERVICE ROLE 读写，前端不直连。

create table if not exists garden_records (
  collection text not null,
  id text not null,
  payload jsonb not null default '{}'::jsonb,
  updated_at timestamptz not null default now(),
  primary key (collection, id)
);

create index if not exists garden_records_collection_idx
  on garden_records (collection);

alter table garden_records enable row level security;

insert into storage.buckets (id, name, public)
values ('garden-photos', 'garden-photos', true)
on conflict (id) do nothing;

drop policy if exists "garden photos public read" on storage.objects;
create policy "garden photos public read"
  on storage.objects for select
  using (bucket_id = 'garden-photos');
