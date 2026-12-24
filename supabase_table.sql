create table if not exists public.lr_yashashri (
  lr_no text primary key,
  data text not null,
  updated timestamptz default now()
);
alter table public.lr_yashashri enable row level security;
