--
-- PostgreSQL database dump
--


-- Dumped from database version 18.7
-- Dumped by pg_dump version 18.7

SET statement_timeout = 0;
SET lock_timeout = 0;
SET idle_in_transaction_session_timeout = 0;
SET transaction_timeout = 0;
SET client_encoding = 'UTF8';
SET standard_conforming_strings = on;
SELECT pg_catalog.set_config('search_path', '', false);
SET check_function_bodies = false;
SET xmloption = content;
SET client_min_messages = warning;
SET row_security = off;

--
-- Data for Name: v4_ref_countries; Type: TABLE DATA; Schema: public; Owner: postgres
--

INSERT INTO public.v4_ref_countries VALUES ('US', 'USA', 'United States', 'NA', true) ON CONFLICT DO NOTHING;
INSERT INTO public.v4_ref_countries VALUES ('DE', 'DEU', 'Germany', 'EMEA', true) ON CONFLICT DO NOTHING;
INSERT INTO public.v4_ref_countries VALUES ('MX', 'MEX', 'Mexico', 'NA', true) ON CONFLICT DO NOTHING;
INSERT INTO public.v4_ref_countries VALUES ('JP', 'JPN', 'Japan', 'APAC', true) ON CONFLICT DO NOTHING;
INSERT INTO public.v4_ref_countries VALUES ('GB', 'GBR', 'United Kingdom', 'EMEA', true) ON CONFLICT DO NOTHING;
INSERT INTO public.v4_ref_countries VALUES ('CN', 'CHN', 'China', 'APAC', true) ON CONFLICT DO NOTHING;
INSERT INTO public.v4_ref_countries VALUES ('IN', 'IND', 'India', 'APAC', true) ON CONFLICT DO NOTHING;


--
-- Data for Name: v4_ref_currencies; Type: TABLE DATA; Schema: public; Owner: postgres
--

INSERT INTO public.v4_ref_currencies VALUES ('USD', 'US Dollar', 2, '$', true) ON CONFLICT DO NOTHING;
INSERT INTO public.v4_ref_currencies VALUES ('EUR', 'Euro', 2, '€', true) ON CONFLICT DO NOTHING;
INSERT INTO public.v4_ref_currencies VALUES ('GBP', 'British Pound', 2, '£', true) ON CONFLICT DO NOTHING;
INSERT INTO public.v4_ref_currencies VALUES ('JPY', 'Japanese Yen', 0, '¥', true) ON CONFLICT DO NOTHING;
INSERT INTO public.v4_ref_currencies VALUES ('MXN', 'Mexican Peso', 2, '$', true) ON CONFLICT DO NOTHING;
INSERT INTO public.v4_ref_currencies VALUES ('CNY', 'Chinese Yuan', 2, '¥', true) ON CONFLICT DO NOTHING;
INSERT INTO public.v4_ref_currencies VALUES ('INR', 'Indian Rupee', 2, '₹', true) ON CONFLICT DO NOTHING;


--
-- Data for Name: v4_ref_incoterms; Type: TABLE DATA; Schema: public; Owner: postgres
--

INSERT INTO public.v4_ref_incoterms VALUES ('EXW', 'Ex Works', 2020, true) ON CONFLICT DO NOTHING;
INSERT INTO public.v4_ref_incoterms VALUES ('FCA', 'Free Carrier', 2020, true) ON CONFLICT DO NOTHING;
INSERT INTO public.v4_ref_incoterms VALUES ('FOB', 'Free On Board', 2020, true) ON CONFLICT DO NOTHING;
INSERT INTO public.v4_ref_incoterms VALUES ('CIF', 'Cost Insurance and Freight', 2020, true) ON CONFLICT DO NOTHING;
INSERT INTO public.v4_ref_incoterms VALUES ('DAP', 'Delivered at Place', 2020, true) ON CONFLICT DO NOTHING;
INSERT INTO public.v4_ref_incoterms VALUES ('DDP', 'Delivered Duty Paid', 2020, true) ON CONFLICT DO NOTHING;


--
-- Data for Name: v4_ref_languages; Type: TABLE DATA; Schema: public; Owner: postgres
--

INSERT INTO public.v4_ref_languages VALUES ('en', 'English', true) ON CONFLICT DO NOTHING;
INSERT INTO public.v4_ref_languages VALUES ('de', 'German', true) ON CONFLICT DO NOTHING;
INSERT INTO public.v4_ref_languages VALUES ('es', 'Spanish', true) ON CONFLICT DO NOTHING;
INSERT INTO public.v4_ref_languages VALUES ('ja', 'Japanese', true) ON CONFLICT DO NOTHING;
INSERT INTO public.v4_ref_languages VALUES ('zh', 'Chinese', true) ON CONFLICT DO NOTHING;


--
-- Data for Name: v4_ref_units_of_measure; Type: TABLE DATA; Schema: public; Owner: postgres
--

INSERT INTO public.v4_ref_units_of_measure VALUES ('EA', 'Each', 'QUANTITY', true) ON CONFLICT DO NOTHING;
INSERT INTO public.v4_ref_units_of_measure VALUES ('KG', 'Kilogram', 'WEIGHT', true) ON CONFLICT DO NOTHING;
INSERT INTO public.v4_ref_units_of_measure VALUES ('HR', 'Hour', 'TIME', true) ON CONFLICT DO NOTHING;
INSERT INTO public.v4_ref_units_of_measure VALUES ('DAY', 'Day', 'TIME', true) ON CONFLICT DO NOTHING;
INSERT INTO public.v4_ref_units_of_measure VALUES ('BOX', 'Box', 'PACKAGING', true) ON CONFLICT DO NOTHING;
INSERT INTO public.v4_ref_units_of_measure VALUES ('SET', 'Set', 'QUANTITY', true) ON CONFLICT DO NOTHING;


--
-- PostgreSQL database dump complete
--



SET search_path TO public;
