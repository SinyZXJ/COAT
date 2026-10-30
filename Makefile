.PHONY: run test test-audio check

run:
	python3 -m coat serve

test:
	python3 -m unittest discover -s tests -v

test-audio:
	node tests/recorder-worklet.test.cjs

check:
	python3 -m compileall -q coat
	python3 -m unittest discover -s tests -v
