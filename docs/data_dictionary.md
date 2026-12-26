# RetailPulse Phase 1A — Observed Data Dictionary

- **Generated (UTC):** 2026-12-26T06:15:44Z
- **Source Directory:** `C:/Users/Sanyog singh sisodia/Projects/Retail_Pulse/data/raw`
- **Method:** Automated schema-agnostic inspection of raw CSV files. Provisional descriptions require human confirmation.

## `olist_customers_dataset.csv` (`olist_customers_dataset`)

- **Relative Path:** `data/raw/olist_customers_dataset.csv`
- **Rows:** 99,441 | **Columns:** 5 | **Size:** 9,033,957 bytes | **Encoding:** `utf-8-sig`
- **Exact Duplicate Rows:** 0 (0.00%)
- **Candidate Single-Column Unique Keys:** `customer_id`
- **Candidate Composite Keys:** None

| # | Column | Inferred Type | Null % | Distinct | Key Classification | Example Values | Provisional Description (Confirm) |
|---:|---|---|---:|---:|---|---|---|
| 1 | `customer_id` | `string` | 0.00% | 99,441 | Candidate PK | 06b8999e2fba1a1fbc88172c00ba8bc7 \| 18955e83d337fd6b2def6b18a428ac77 \| 4e7b3e00288586ebd08712fdd0374a03 | Observed candidate unique identifier ('customer id') [PROVISIONAL - requires human confirmation] |
| 2 | `customer_unique_id` | `string` | 0.00% | 96,096 | Non-Unique Identifier | 861eff4711a542e4b93843c6dd7febb0 \| 290c77bc529b7ac935b93aa66c333dc3 \| 060e732b5b29e8181a18229c7b0b2b5e | Observed identifier or code attribute ('customer unique id') [PROVISIONAL - requires human confirmation] |
| 3 | `customer_zip_code_prefix` | `integer` | 0.00% | 14,994 | Candidate FK -> olist_geolocation_dataset.geolocation_zip_code_prefix (N:M) | 14409 \| 09790 \| 01151 | Observed identifier or code attribute ('customer zip code prefix') [PROVISIONAL - requires human confirmation] |
| 4 | `customer_city` | `string` | 0.00% | 4,119 | Attribute / Measure | franca \| sao bernardo do campo \| sao paulo | Observed text or categorical attribute ('customer city') [PROVISIONAL - requires human confirmation] |
| 5 | `customer_state` | `string` | 0.00% | 27 | Attribute / Measure | SP \| SC \| MG | Observed text or categorical attribute ('customer state') [PROVISIONAL - requires human confirmation] |

## `olist_geolocation_dataset.csv` (`olist_geolocation_dataset`)

- **Relative Path:** `data/raw/olist_geolocation_dataset.csv`
- **Rows:** 1,000,163 | **Columns:** 5 | **Size:** 61,273,883 bytes | **Encoding:** `utf-8-sig`
- **Exact Duplicate Rows:** 261,831 (26.18%)
- **Candidate Single-Column Unique Keys:** None
- **Candidate Composite Keys:** None

| # | Column | Inferred Type | Null % | Distinct | Key Classification | Example Values | Provisional Description (Confirm) |
|---:|---|---|---:|---:|---|---|---|
| 1 | `geolocation_zip_code_prefix` | `integer` | 0.00% | 19,015 | Non-Unique Identifier | 01037 \| 01046 \| 01041 | Observed identifier or code attribute ('geolocation zip code prefix') [PROVISIONAL - requires human confirmation] |
| 2 | `geolocation_lat` | `float` | 0.00% | 717,372 | Attribute / Measure | -23.54562128115268 \| -23.546081127035535 \| -23.54612896641469 | Observed numeric measure or quantity ('geolocation lat') [PROVISIONAL - requires human confirmation] |
| 3 | `geolocation_lng` | `float` | 0.00% | 717,615 | Attribute / Measure | -46.63929204800168 \| -46.64482029837157 \| -46.64295148361138 | Observed numeric measure or quantity ('geolocation lng') [PROVISIONAL - requires human confirmation] |
| 4 | `geolocation_city` | `string` | 0.00% | 8,010 | Attribute / Measure | sao paulo \| são paulo \| sao bernardo do campo | Observed text or categorical attribute ('geolocation city') [PROVISIONAL - requires human confirmation] |
| 5 | `geolocation_state` | `string` | 0.00% | 27 | Attribute / Measure | SP \| RN \| AC | Observed text or categorical attribute ('geolocation state') [PROVISIONAL - requires human confirmation] |

## `olist_order_items_dataset.csv` (`olist_order_items_dataset`)

- **Relative Path:** `data/raw/olist_order_items_dataset.csv`
- **Rows:** 112,650 | **Columns:** 7 | **Size:** 15,438,671 bytes | **Encoding:** `utf-8-sig`
- **Exact Duplicate Rows:** 0 (0.00%)
- **Candidate Single-Column Unique Keys:** None
- **Candidate Composite Keys:** `(order_id, order_item_id)`

| # | Column | Inferred Type | Null % | Distinct | Key Classification | Example Values | Provisional Description (Confirm) |
|---:|---|---|---:|---:|---|---|---|
| 1 | `order_id` | `string` | 0.00% | 98,666 | Candidate FK -> olist_orders_dataset.order_id (N:1), olist_order_payments_dataset.order_id (N:M), olist_order_reviews_dataset.order_id (N:M) | 00010242fe8c5a6d1ba2dd792cb16214 \| 00018f77f2f0320c557190d7a144bdd3 \| 000229ec398224ef6ca0657da4fc703e | Observed identifier or code attribute ('order id') [PROVISIONAL - requires human confirmation] |
| 2 | `order_item_id` | `integer` | 0.00% | 21 | Non-Unique Identifier | 1 \| 2 \| 3 | Observed identifier or code attribute ('order item id') [PROVISIONAL - requires human confirmation] |
| 3 | `product_id` | `string` | 0.00% | 32,951 | Candidate FK -> olist_products_dataset.product_id (N:1) | 4244733e06e7ecb4970a6e2683c13e61 \| e5f2d52b802189ee658865ca93d83a8f \| c777355d18b72b67abbeef9df44fd0fd | Observed identifier or code attribute ('product id') [PROVISIONAL - requires human confirmation] |
| 4 | `seller_id` | `string` | 0.00% | 3,095 | Candidate FK -> olist_sellers_dataset.seller_id (N:1) | 48436dade18ac8b2bce089ec2a041202 \| dd7ddc04e1b6c2c614352b383efe2d36 \| 5b51032eddd242adc84c38acab88f23d | Observed identifier or code attribute ('seller id') [PROVISIONAL - requires human confirmation] |
| 5 | `shipping_limit_date` | `timestamp` | 0.00% | 93,318 | Attribute / Measure | 2017-09-19 09:45:35 \| 2017-05-03 11:05:13 \| 2018-01-18 14:48:30 | Observed date/timestamp attribute ('shipping limit date') [PROVISIONAL - requires human confirmation] |
| 6 | `price` | `float` | 0.00% | 5,968 | Attribute / Measure | 58.90 \| 239.90 \| 199.00 | Observed numeric measure or quantity ('price') [PROVISIONAL - requires human confirmation] |
| 7 | `freight_value` | `float` | 0.00% | 6,999 | Attribute / Measure | 13.29 \| 19.93 \| 17.87 | Observed numeric measure or quantity ('freight value') [PROVISIONAL - requires human confirmation] |

## `olist_order_payments_dataset.csv` (`olist_order_payments_dataset`)

- **Relative Path:** `data/raw/olist_order_payments_dataset.csv`
- **Rows:** 103,886 | **Columns:** 5 | **Size:** 5,777,138 bytes | **Encoding:** `utf-8-sig`
- **Exact Duplicate Rows:** 0 (0.00%)
- **Candidate Single-Column Unique Keys:** None
- **Candidate Composite Keys:** `(order_id, payment_sequential)`

| # | Column | Inferred Type | Null % | Distinct | Key Classification | Example Values | Provisional Description (Confirm) |
|---:|---|---|---:|---:|---|---|---|
| 1 | `order_id` | `string` | 0.00% | 99,440 | Candidate FK -> olist_orders_dataset.order_id (N:1) | b81ef226f3fe1789b1e8b2acac839d17 \| a9810da82917af2d9aefd1278f1dcfa0 \| 25e8ea4e93396b6fa0d3dd708e76c1bd | Observed identifier or code attribute ('order id') [PROVISIONAL - requires human confirmation] |
| 2 | `payment_sequential` | `integer` | 0.00% | 29 | Attribute / Measure | 1 \| 2 \| 4 | Observed numeric measure or quantity ('payment sequential') [PROVISIONAL - requires human confirmation] |
| 3 | `payment_type` | `string` | 0.00% | 5 | Attribute / Measure | credit_card \| boleto \| voucher | Observed text or categorical attribute ('payment type') [PROVISIONAL - requires human confirmation] |
| 4 | `payment_installments` | `integer` | 0.00% | 24 | Attribute / Measure | 8 \| 1 \| 2 | Observed numeric measure or quantity ('payment installments') [PROVISIONAL - requires human confirmation] |
| 5 | `payment_value` | `float` | 0.00% | 29,077 | Attribute / Measure | 99.33 \| 24.39 \| 65.71 | Observed numeric measure or quantity ('payment value') [PROVISIONAL - requires human confirmation] |

## `olist_order_reviews_dataset.csv` (`olist_order_reviews_dataset`)

- **Relative Path:** `data/raw/olist_order_reviews_dataset.csv`
- **Rows:** 99,224 | **Columns:** 7 | **Size:** 14,451,670 bytes | **Encoding:** `utf-8-sig`
- **Exact Duplicate Rows:** 0 (0.00%)
- **Candidate Single-Column Unique Keys:** None
- **Candidate Composite Keys:** `(review_id, order_id)`

| # | Column | Inferred Type | Null % | Distinct | Key Classification | Example Values | Provisional Description (Confirm) |
|---:|---|---|---:|---:|---|---|---|
| 1 | `review_id` | `string` | 0.00% | 98,410 | Broken Key Candidate | 7bc2406110b926393aa56f80a40eba40 \| 80e641a11e56f04c1ad469d5645fdfde \| 228ce5500dc1d8e020d8d1322874b6f0 | Observed identifier or code attribute ('review id') [PROVISIONAL - requires human confirmation] |
| 2 | `order_id` | `string` | 0.00% | 98,673 | Candidate FK -> olist_orders_dataset.order_id (N:1), olist_order_payments_dataset.order_id (N:M) | 73fc7af87114b39712e6da79b0a377eb \| a548910a1c6147796b98fdf73dbeba33 \| f9e4b658b201a9f2ecdecbb34bed034b | Observed identifier or code attribute ('order id') [PROVISIONAL - requires human confirmation] |
| 3 | `review_score` | `integer` | 0.00% | 5 | Attribute / Measure | 4 \| 5 \| 1 | Observed numeric measure or quantity ('review score') [PROVISIONAL - requires human confirmation] |
| 4 | `review_comment_title` | `string` | 88.34% | 4,178 | Attribute / Measure | recomendo \| Super recomendo \| Não chegou meu produto | Observed text or categorical attribute ('review comment title') [PROVISIONAL - requires human confirmation] |
| 5 | `review_comment_message` | `string` | 58.73% | 35,616 | Attribute / Measure | Recebi bem antes do prazo estipulado. \| Parabéns lojas lannister adorei comprar pela Internet seguro e prático Parabéns  \| aparelho eficiente. no site a marca do aparelho esta impresso como 3desinfector  | Observed text or categorical attribute ('review comment message') [PROVISIONAL - requires human confirmation] |
| 6 | `review_creation_date` | `timestamp` | 0.00% | 636 | Attribute / Measure | 2018-01-18 00:00:00 \| 2018-03-10 00:00:00 \| 2018-02-17 00:00:00 | Observed date/timestamp attribute ('review creation date') [PROVISIONAL - requires human confirmation] |
| 7 | `review_answer_timestamp` | `timestamp` | 0.00% | 98,248 | Attribute / Measure | 2018-01-18 21:46:59 \| 2018-03-11 03:05:13 \| 2018-02-18 14:36:24 | Observed date/timestamp attribute ('review answer timestamp') [PROVISIONAL - requires human confirmation] |

## `olist_orders_dataset.csv` (`olist_orders_dataset`)

- **Relative Path:** `data/raw/olist_orders_dataset.csv`
- **Rows:** 99,441 | **Columns:** 8 | **Size:** 17,654,914 bytes | **Encoding:** `utf-8-sig`
- **Exact Duplicate Rows:** 0 (0.00%)
- **Candidate Single-Column Unique Keys:** `order_id`, `customer_id`
- **Candidate Composite Keys:** None

| # | Column | Inferred Type | Null % | Distinct | Key Classification | Example Values | Provisional Description (Confirm) |
|---:|---|---|---:|---:|---|---|---|
| 1 | `order_id` | `string` | 0.00% | 99,441 | Candidate PK | e481f51cbdc54678b7cc49136f2d6af7 \| 53cdb2fc8bc7dce0b6741e2150273451 \| 47770eb9100c2d0c44946d9cf07ec65d | Observed candidate unique identifier ('order id') [PROVISIONAL - requires human confirmation] |
| 2 | `customer_id` | `string` | 0.00% | 99,441 | Candidate PK | 9ef432eb6251297304e76186b10a928d \| b0830fb4747a6c6d20dea0b8c802d7ef \| 41ce2a54c0b03bf3443c3d931a367089 | Observed candidate unique identifier ('customer id') [PROVISIONAL - requires human confirmation] |
| 3 | `order_status` | `string` | 0.00% | 8 | Attribute / Measure | delivered \| invoiced \| shipped | Observed text or categorical attribute ('order status') [PROVISIONAL - requires human confirmation] |
| 4 | `order_purchase_timestamp` | `timestamp` | 0.00% | 98,875 | Attribute / Measure | 2017-10-02 10:56:33 \| 2018-07-24 20:41:37 \| 2018-08-08 08:38:49 | Observed date/timestamp attribute ('order purchase timestamp') [PROVISIONAL - requires human confirmation] |
| 5 | `order_approved_at` | `timestamp` | 0.16% | 90,733 | Attribute / Measure | 2017-10-02 11:07:15 \| 2018-07-26 03:24:27 \| 2018-08-08 08:55:23 | Observed date/timestamp attribute ('order approved at') [PROVISIONAL - requires human confirmation] |
| 6 | `order_delivered_carrier_date` | `timestamp` | 1.79% | 81,018 | Attribute / Measure | 2017-10-04 19:55:00 \| 2018-07-26 14:31:00 \| 2018-08-08 13:50:00 | Observed date/timestamp attribute ('order delivered carrier date') [PROVISIONAL - requires human confirmation] |
| 7 | `order_delivered_customer_date` | `timestamp` | 2.98% | 95,664 | Attribute / Measure | 2017-10-10 21:25:13 \| 2018-08-07 15:27:45 \| 2018-08-17 18:06:29 | Observed date/timestamp attribute ('order delivered customer date') [PROVISIONAL - requires human confirmation] |
| 8 | `order_estimated_delivery_date` | `timestamp` | 0.00% | 459 | Attribute / Measure | 2017-10-18 00:00:00 \| 2018-08-13 00:00:00 \| 2018-09-04 00:00:00 | Observed date/timestamp attribute ('order estimated delivery date') [PROVISIONAL - requires human confirmation] |

## `olist_products_dataset.csv` (`olist_products_dataset`)

- **Relative Path:** `data/raw/olist_products_dataset.csv`
- **Rows:** 32,951 | **Columns:** 9 | **Size:** 2,379,446 bytes | **Encoding:** `utf-8-sig`
- **Exact Duplicate Rows:** 0 (0.00%)
- **Candidate Single-Column Unique Keys:** `product_id`
- **Candidate Composite Keys:** None

| # | Column | Inferred Type | Null % | Distinct | Key Classification | Example Values | Provisional Description (Confirm) |
|---:|---|---|---:|---:|---|---|---|
| 1 | `product_id` | `string` | 0.00% | 32,951 | Candidate PK | 1e9e8ef04dbcff4541ed26657ea517e5 \| 3aa071139cb16b67ca9e5dea641aaa2f \| 96bd76ec8810374ed1b65e291975717f | Observed candidate unique identifier ('product id') [PROVISIONAL - requires human confirmation] |
| 2 | `product_category_name` | `string` | 1.85% | 73 | Candidate FK -> product_category_name_translation.product_category_name (N:1) | perfumaria \| artes \| esporte_lazer | Observed text or categorical attribute ('product category name') [PROVISIONAL - requires human confirmation] |
| 3 | `product_name_lenght` | `integer` | 1.85% | 66 | Attribute / Measure | 40 \| 44 \| 46 | Observed numeric measure or quantity ('product name lenght') [PROVISIONAL - requires human confirmation] |
| 4 | `product_description_lenght` | `integer` | 1.85% | 2,960 | Attribute / Measure | 287 \| 276 \| 250 | Observed numeric measure or quantity ('product description lenght') [PROVISIONAL - requires human confirmation] |
| 5 | `product_photos_qty` | `integer` | 1.85% | 19 | Attribute / Measure | 1 \| 4 \| 2 | Observed numeric measure or quantity ('product photos qty') [PROVISIONAL - requires human confirmation] |
| 6 | `product_weight_g` | `integer` | 0.01% | 2,204 | Attribute / Measure | 225 \| 1000 \| 154 | Observed numeric measure or quantity ('product weight g') [PROVISIONAL - requires human confirmation] |
| 7 | `product_length_cm` | `integer` | 0.01% | 99 | Attribute / Measure | 16 \| 30 \| 18 | Observed numeric measure or quantity ('product length cm') [PROVISIONAL - requires human confirmation] |
| 8 | `product_height_cm` | `integer` | 0.01% | 102 | Attribute / Measure | 10 \| 18 \| 9 | Observed numeric measure or quantity ('product height cm') [PROVISIONAL - requires human confirmation] |
| 9 | `product_width_cm` | `integer` | 0.01% | 95 | Attribute / Measure | 14 \| 20 \| 15 | Observed numeric measure or quantity ('product width cm') [PROVISIONAL - requires human confirmation] |

## `olist_sellers_dataset.csv` (`olist_sellers_dataset`)

- **Relative Path:** `data/raw/olist_sellers_dataset.csv`
- **Rows:** 3,095 | **Columns:** 4 | **Size:** 174,703 bytes | **Encoding:** `utf-8-sig`
- **Exact Duplicate Rows:** 0 (0.00%)
- **Candidate Single-Column Unique Keys:** `seller_id`
- **Candidate Composite Keys:** None

| # | Column | Inferred Type | Null % | Distinct | Key Classification | Example Values | Provisional Description (Confirm) |
|---:|---|---|---:|---:|---|---|---|
| 1 | `seller_id` | `string` | 0.00% | 3,095 | Candidate PK | 3442f8959a84dea7ee197c632cb2df15 \| d1b65fc7debc3361ea86b5f14c68d2e2 \| ce3ad9de960102d0677a81f5d0bb7b2d | Observed candidate unique identifier ('seller id') [PROVISIONAL - requires human confirmation] |
| 2 | `seller_zip_code_prefix` | `integer` | 0.00% | 2,246 | Candidate FK -> olist_geolocation_dataset.geolocation_zip_code_prefix (N:M), olist_customers_dataset.customer_zip_code_prefix (N:M) | 13023 \| 13844 \| 20031 | Observed identifier or code attribute ('seller zip code prefix') [PROVISIONAL - requires human confirmation] |
| 3 | `seller_city` | `string` | 0.00% | 611 | Attribute / Measure | campinas \| mogi guacu \| rio de janeiro | Observed text or categorical attribute ('seller city') [PROVISIONAL - requires human confirmation] |
| 4 | `seller_state` | `string` | 0.00% | 23 | Attribute / Measure | SP \| RJ \| PE | Observed text or categorical attribute ('seller state') [PROVISIONAL - requires human confirmation] |

## `product_category_name_translation.csv` (`product_category_name_translation`)

- **Relative Path:** `data/raw/product_category_name_translation.csv`
- **Rows:** 71 | **Columns:** 2 | **Size:** 2,613 bytes | **Encoding:** `utf-8-sig`
- **Exact Duplicate Rows:** 0 (0.00%)
- **Candidate Single-Column Unique Keys:** `product_category_name`, `product_category_name_english`
- **Candidate Composite Keys:** None

| # | Column | Inferred Type | Null % | Distinct | Key Classification | Example Values | Provisional Description (Confirm) |
|---:|---|---|---:|---:|---|---|---|
| 1 | `product_category_name` | `string` | 0.00% | 71 | Candidate PK | beleza_saude \| informatica_acessorios \| automotivo | Observed candidate unique identifier ('product category name') [PROVISIONAL - requires human confirmation] |
| 2 | `product_category_name_english` | `string` | 0.00% | 71 | Candidate PK | health_beauty \| computers_accessories \| auto | Observed candidate unique identifier ('product category name english') [PROVISIONAL - requires human confirmation] |
