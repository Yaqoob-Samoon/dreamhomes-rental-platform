-- PostgreSQL DDL emitted by 071e203 Base.metadata.create_all (SQLAlchemy 2.0.54).
CREATE TYPE userrole AS ENUM ('TENANT', 'LANDLORD', 'ADMIN');

CREATE TYPE propertystatus AS ENUM ('DRAFT', 'PENDING_REVIEW', 'PUBLISHED', 'REJECTED', 'SUSPENDED', 'EXPIRED', 'RENTED', 'ARCHIVED');

CREATE TYPE applicationstatus AS ENUM ('PENDING', 'APPROVED', 'REJECTED');

CREATE TABLE users (
	id SERIAL NOT NULL,
	name VARCHAR,
	email VARCHAR,
	password_hash VARCHAR,
	phone VARCHAR,
	role userrole,
	created_at TIMESTAMP WITHOUT TIME ZONE,
	is_blocked BOOLEAN,
	is_verified BOOLEAN,
	verification_token VARCHAR,
	verification_expires TIMESTAMP WITHOUT TIME ZONE,
	reset_password_token VARCHAR,
	reset_password_expires TIMESTAMP WITHOUT TIME ZONE,
	PRIMARY KEY (id)
);

CREATE INDEX ix_users_reset_password_token ON users (reset_password_token);

CREATE INDEX ix_users_name ON users (name);

CREATE UNIQUE INDEX ix_users_email ON users (email);

CREATE INDEX ix_users_verification_token ON users (verification_token);

CREATE INDEX ix_users_id ON users (id);

CREATE TABLE auth_attempts (
	id BIGSERIAL NOT NULL,
	bucket VARCHAR(64) NOT NULL,
	occurred_at TIMESTAMP WITH TIME ZONE NOT NULL,
	expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
	PRIMARY KEY (id)
);

CREATE INDEX ix_auth_attempts_expires_at ON auth_attempts (expires_at);

CREATE INDEX ix_auth_attempts_bucket_time ON auth_attempts (bucket, occurred_at);

CREATE TABLE session_versions (
	user_id INTEGER NOT NULL,
	version INTEGER NOT NULL,
	PRIMARY KEY (user_id),
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE TABLE properties (
	id SERIAL NOT NULL,
	landlord_id INTEGER,
	title VARCHAR,
	description VARCHAR,
	property_type VARCHAR,
	location VARCHAR,
	city VARCHAR,
	rent FLOAT,
	bedrooms INTEGER,
	bathrooms INTEGER,
	area FLOAT,
	parking BOOLEAN,
	furnished BOOLEAN,
	status propertystatus,
	published_at TIMESTAMP WITHOUT TIME ZONE,
	expires_at TIMESTAMP WITHOUT TIME ZONE,
	created_at TIMESTAMP WITHOUT TIME ZONE,
	updated_at TIMESTAMP WITHOUT TIME ZONE,
	PRIMARY KEY (id),
	FOREIGN KEY(landlord_id) REFERENCES users (id)
);

CREATE INDEX ix_properties_location ON properties (location);

CREATE INDEX ix_properties_city ON properties (city);

CREATE INDEX ix_properties_title ON properties (title);

CREATE INDEX ix_properties_id ON properties (id);

CREATE INDEX ix_properties_rent ON properties (rent);

CREATE TABLE notifications (
	id SERIAL NOT NULL,
	user_id INTEGER,
	type VARCHAR,
	message VARCHAR,
	related_id INTEGER,
	is_read BOOLEAN,
	created_at TIMESTAMP WITHOUT TIME ZONE,
	PRIMARY KEY (id),
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE INDEX ix_notifications_id ON notifications (id);

CREATE TABLE property_images (
	id SERIAL NOT NULL,
	property_id INTEGER,
	image_url VARCHAR,
	PRIMARY KEY (id),
	FOREIGN KEY(property_id) REFERENCES properties (id)
);

CREATE INDEX ix_property_images_id ON property_images (id);

CREATE TABLE favorites (
	id SERIAL NOT NULL,
	user_id INTEGER,
	property_id INTEGER,
	created_at TIMESTAMP WITHOUT TIME ZONE,
	PRIMARY KEY (id),
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE,
	FOREIGN KEY(property_id) REFERENCES properties (id) ON DELETE CASCADE
);

CREATE INDEX ix_favorites_id ON favorites (id);

CREATE TABLE inquiries (
	id SERIAL NOT NULL,
	tenant_id INTEGER,
	landlord_id INTEGER,
	property_id INTEGER,
	message VARCHAR,
	status VARCHAR,
	created_at TIMESTAMP WITHOUT TIME ZONE,
	PRIMARY KEY (id),
	FOREIGN KEY(tenant_id) REFERENCES users (id),
	FOREIGN KEY(landlord_id) REFERENCES users (id),
	FOREIGN KEY(property_id) REFERENCES properties (id)
);

CREATE INDEX ix_inquiries_id ON inquiries (id);

CREATE TABLE messages (
	id SERIAL NOT NULL,
	sender_id INTEGER,
	receiver_id INTEGER,
	property_id INTEGER,
	message VARCHAR,
	is_read BOOLEAN,
	created_at TIMESTAMP WITHOUT TIME ZONE,
	PRIMARY KEY (id),
	FOREIGN KEY(sender_id) REFERENCES users (id),
	FOREIGN KEY(receiver_id) REFERENCES users (id),
	FOREIGN KEY(property_id) REFERENCES properties (id)
);

CREATE INDEX ix_messages_id ON messages (id);

CREATE TABLE rental_applications (
	id SERIAL NOT NULL,
	tenant_id INTEGER,
	landlord_id INTEGER,
	property_id INTEGER,
	move_in_date TIMESTAMP WITHOUT TIME ZONE,
	occupants INTEGER,
	message VARCHAR,
	status applicationstatus,
	created_at TIMESTAMP WITHOUT TIME ZONE,
	updated_at TIMESTAMP WITHOUT TIME ZONE,
	PRIMARY KEY (id),
	FOREIGN KEY(tenant_id) REFERENCES users (id),
	FOREIGN KEY(landlord_id) REFERENCES users (id),
	FOREIGN KEY(property_id) REFERENCES properties (id)
);

CREATE INDEX ix_rental_applications_id ON rental_applications (id);

CREATE TABLE reviews (
	id SERIAL NOT NULL,
	tenant_id INTEGER,
	property_id INTEGER,
	rating INTEGER,
	comment VARCHAR,
	created_at TIMESTAMP WITHOUT TIME ZONE,
	PRIMARY KEY (id),
	FOREIGN KEY(tenant_id) REFERENCES users (id),
	FOREIGN KEY(property_id) REFERENCES properties (id)
);

CREATE INDEX ix_reviews_id ON reviews (id);
