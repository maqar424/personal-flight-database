-- An airport that is not in the seed list is added from a log, which gives only its code and city.
ALTER TABLE airport ALTER COLUMN name DROP NOT NULL;
