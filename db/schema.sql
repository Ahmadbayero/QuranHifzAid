-- Quran Hifz Aid — Supabase schema
-- Run this in the Supabase SQL editor.

-- profiles: app-level user data, linked to auth.users
create table if not exists public.profiles (
    user_id uuid primary key references auth.users(id) on delete cascade,
    email text default '',
    free_seconds_remaining int default 600,
    purchased_seconds_remaining int default 0,
    created_at timestamptz default now()
);

-- subscriptions: DoDo Payments subscription state
create table if not exists public.subscriptions (
    id bigserial primary key,
    user_id uuid references public.profiles(user_id) on delete set null,
    dodo_subscription_id text unique,
    dodo_customer_id text,
    status text default 'inactive',  -- 'active' | 'inactive' | 'on_hold' | 'canceled'
    plan_code text default 'monthly', -- 'monthly' | 'yearly'
    current_period_start timestamptz,
    current_period_end timestamptz,
    created_at timestamptz default now(),
    updated_at timestamptz default now()
);

-- usage_ledger: per-session usage records
create table if not exists public.usage_ledger (
    id bigserial primary key,
    user_id uuid not null references public.profiles(user_id) on delete cascade,
    session_id text,
    seconds int not null,
    free_seconds int default 0,
    paid_seconds int default 0,
    purchased_seconds int default 0,
    created_at timestamptz default now()
);

-- topups: one-time "extra hours" purchases, keyed by payment for idempotency
create table if not exists public.topups (
    payment_id text primary key,
    user_id uuid not null references public.profiles(user_id) on delete cascade,
    hours int not null,
    created_at timestamptz default now()
);

-- inference_sessions: session lifecycle tracking
create table if not exists public.inference_sessions (
    id bigserial primary key,
    session_id text unique not null,
    user_id uuid not null references public.profiles(user_id) on delete cascade,
    allowed_seconds int not null,
    actual_seconds int default 0,
    status text default 'pending', -- 'pending' | 'active' | 'completed' | 'failed'
    created_at timestamptz default now(),
    updated_at timestamptz default now()
);

-- indexes
create index if not exists idx_subscriptions_user on public.subscriptions(user_id);
create index if not exists idx_subscriptions_dodo on public.subscriptions(dodo_subscription_id);
create index if not exists idx_usage_user on public.usage_ledger(user_id);
create index if not exists idx_usage_created on public.usage_ledger(created_at);
create index if not exists idx_sessions_user on public.inference_sessions(user_id);

-- RLS: users can only read their own data
alter table public.profiles enable row level security;
alter table public.subscriptions enable row level security;
alter table public.usage_ledger enable row level security;
alter table public.inference_sessions enable row level security;
alter table public.topups enable row level security;

create policy "Users read own profile" on public.profiles
    for select using (auth.uid() = user_id);

create policy "Users read own subscriptions" on public.subscriptions
    for select using (auth.uid() = user_id);

create policy "Users read own usage" on public.usage_ledger
    for select using (auth.uid() = user_id);

create policy "Users read own sessions" on public.inference_sessions
    for select using (auth.uid() = user_id);

create policy "Users read own topups" on public.topups
    for select using (auth.uid() = user_id);

-- Trigger: auto-create profile on new auth user.
-- free_seconds_remaining comes from the column default above, so the trial
-- allowance lives in exactly one place (the default), not in trigger code.
create or replace function public.handle_new_user()
returns trigger
language plpgsql
security definer
as $$
begin
    insert into public.profiles (user_id, email)
    values (new.id, new.email)
    on conflict (user_id) do nothing;
    return new;
end;
$$;

drop trigger if exists on_auth_user_created on auth.users;
create trigger on_auth_user_created
    after insert on auth.users
    for each row execute function public.handle_new_user();
