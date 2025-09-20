# Simple developer make commands
.PHONY: dev build up test shell

dev:
	docker-compose up --build

build:
	docker build -t dreamjobstudio:local .

up:
	docker-compose up -d --build

shell:
	docker-compose run --rm web /bin/sh

test:
	# Run tests inside the container
	docker-compose run --rm web /bin/sh -c "python -m pytest api/tests -q"
