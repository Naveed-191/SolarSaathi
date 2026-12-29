-- SolarSaathi AI - PostgreSQL schema + sample data
-- Run this in pgAdmin (Query Tool) on the database "solarsaathi".


CREATE TABLE customers (
    id SERIAL PRIMARY KEY,
    name VARCHAR(100) NOT NULL,
    phone VARCHAR(20) UNIQUE NOT NULL,
    city VARCHAR(50) NOT NULL,
    created_at TIMESTAMP DEFAULT NOW()
);

CREATE TABLE products (
    id SERIAL PRIMARY KEY,
    category VARCHAR(30) NOT NULL,      -- panel / inverter / battery
    name VARCHAR(100) NOT NULL,
    type VARCHAR(20) DEFAULT '',        -- on-grid / hybrid (inverters)
    capacity VARCHAR(30),
    price NUMERIC(12,2) NOT NULL,
    in_stock BOOLEAN DEFAULT TRUE
);

CREATE TABLE quotations (
    id SERIAL PRIMARY KEY,
    quotation_no VARCHAR(40) UNIQUE NOT NULL,
    customer_id INT REFERENCES customers(id),
    monthly_units INT,
    system_kw NUMERIC(5,2),
    system_type VARCHAR(20),
    total_cost NUMERIC(12,2),
    monthly_saving NUMERIC(12,2),
    payback_years NUMERIC(4,1),
    installment_months INT DEFAULT 0,
    pdf_file VARCHAR(300),
    created_at TIMESTAMP DEFAULT NOW()
);

CREATE TABLE survey_slots (
    id SERIAL PRIMARY KEY,
    slot_date DATE NOT NULL,
    slot_time TIME NOT NULL,
    is_booked BOOLEAN DEFAULT FALSE,
    UNIQUE (slot_date, slot_time)
);

CREATE TABLE bookings (
    id SERIAL PRIMARY KEY,
    customer_id INT REFERENCES customers(id),
    slot_id INT REFERENCES survey_slots(id),
    address TEXT,
    status VARCHAR(20) DEFAULT 'booked',
    created_at TIMESTAMP DEFAULT NOW()
);

-- Products (same as data/products.json)
INSERT INTO products (category, name, type, capacity, price, in_stock) VALUES
  ('panel', 'SunMax 585W', '', '585W', 17500, TRUE),
  ('panel', 'SunMax 450W', '', '450W', 13000, TRUE),
  ('inverter', 'GridLink 6kW', 'on-grid', '6kW', 150000, TRUE),
  ('inverter', 'GridLink 10kW', 'on-grid', '10kW', 230000, TRUE),
  ('inverter', 'GridLink 15kW', 'on-grid', '15kW', 320000, FALSE),
  ('inverter', 'VoltMax 6kW Hybrid', 'hybrid', '6kW', 210000, TRUE),
  ('inverter', 'VoltMax 10kW Hybrid', 'hybrid', '10kW', 320000, TRUE),
  ('inverter', 'VoltMax 15kW Hybrid', 'hybrid', '15kW', 430000, TRUE),
  ('battery', 'PowerCell 5kWh', '', '5kWh', 280000, TRUE),
  ('battery', 'PowerCell 10kWh', '', '10kWh', 520000, TRUE);

-- Survey slots: next 14 days (except Sunday), 10:00, 12:00, 15:00
INSERT INTO survey_slots (slot_date, slot_time)
SELECT d::date, t::time
FROM generate_series(CURRENT_DATE + 1, CURRENT_DATE + 14, INTERVAL '1 day') AS d,
     (VALUES ('10:00'), ('12:00'), ('15:00')) AS times(t)
WHERE EXTRACT(DOW FROM d) <> 0;

