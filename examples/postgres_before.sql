-- Apply to a newly created disposable database only.
CREATE TYPE public.order_state AS ENUM ('pending', 'paid');
CREATE TABLE public.customers (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name text NOT NULL
);
CREATE TABLE public.orders (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    customer_id bigint REFERENCES public.customers(id),
    state public.order_state NOT NULL DEFAULT 'pending',
    amount numeric(10, 2) CHECK (amount >= 0)
);
CREATE INDEX orders_customer_idx ON public.orders(customer_id);
CREATE VIEW public.order_summary AS SELECT id, customer_id, amount FROM public.orders;
CREATE SEQUENCE public.batch_number START WITH 100 INCREMENT BY 1;
