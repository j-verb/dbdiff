-- Apply to a newly created disposable database only.
CREATE TYPE public.order_state AS ENUM ('pending', 'paid', 'cancelled');
CREATE TABLE public.customers (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name text NOT NULL,
    email text UNIQUE
);
CREATE TABLE public.orders (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    customer_id bigint NOT NULL REFERENCES public.customers(id) ON DELETE CASCADE,
    state public.order_state NOT NULL DEFAULT 'pending',
    amount numeric(12, 2) CHECK (amount >= 0),
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX orders_customer_idx ON public.orders(customer_id);
CREATE INDEX orders_created_idx ON public.orders(created_at DESC);
CREATE VIEW public.order_summary AS SELECT id, customer_id, amount, created_at FROM public.orders;
CREATE SEQUENCE public.batch_number START WITH 100 INCREMENT BY 5;
CREATE TABLE public.products (id bigint PRIMARY KEY, price numeric(12, 2) NOT NULL);
