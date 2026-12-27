#!/bin/sh
git update-ref "refs/tags/$(printf 'odd\377')" HEAD
