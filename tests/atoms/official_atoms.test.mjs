// Copyright 2026 The Oxygen Browser Authors
// Use of this source code is governed by a BSD-style license that can be
// found in the LICENSE file.

// Tests what the Atoms of Oxygen decide, without a browser:
//   node --test tests/atoms/official_atoms.test.mjs
// OXYGEN_SRC is the patched Chromium source, O:\src by default.

import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import {test} from 'node:test';

const atoms = path.join(process.env.OXYGEN_SRC || 'O:/src',
                        'chrome/browser/oxygen/atoms/builtin');

// The files are modules without a package.json that says so.
function load(file) {
  const code = fs.readFileSync(path.join(atoms, file));
  return import(`data:text/javascript;base64,${code.toString('base64')}`);
}

const {DEFAULTS, plan} = await load('resource_manager/policy.js');
const {DEFAULT_RULES, cleanPart, findRule, pathFor} = await load('file_system/rules.js');
const {ACTIONS, TRIGGERS, createBlock, isDue, matchesSite, opensSite, themeFrom} =
    await load('automata/blocks.js');
const {PARTS, PRESETS, contrast} = await load('theme_studio/themes.js');

const MEMORY = {totalMb: 16000, availableMb: 8000};

function tab(id, minutes, more = {}) {
  return {
    id, url: `https://site${id}.example/`, inactiveSeconds: minutes * 60,
    memoryKb: 200 * 1024, active: false, audible: false, pinned: false,
    discarded: false, frozen: false, edited: false, busy: false, ...more,
  };
}

test('Resource Manager pauses, then suspends', () => {
  assert.deepEqual(plan([tab(1, 1), tab(2, 10), tab(3, 90)], MEMORY, DEFAULTS),
                   {pause: [2], suspend: [3]});
});

test('Resource Manager leaves tabs in use alone', () => {
  const tabs = ['active', 'audible', 'pinned', 'edited', 'busy'].map(
      (key, i) => tab(i, 10000, {[key]: true}));
  tabs.push(tab(9, 10000, {url: 'chrome://settings/'}));
  const starved = {totalMb: 16000, availableMb: 100};
  assert.deepEqual(plan(tabs, starved, {...DEFAULTS, maxLoaded: 1, tabLimitMb: 1}),
                   {pause: [], suspend: []});
});

test('Resource Manager keeps its limits, oldest first', () => {
  const tabs = [tab(1, 1), tab(2, 4), tab(3, 3), tab(4, 0, {active: true})];
  assert.deepEqual(plan(tabs, MEMORY, {...DEFAULTS, maxLoaded: 2}).suspend, [2, 3]);
  assert.deepEqual(plan(tabs, {totalMb: 16000, availableMb: 1300}, DEFAULTS).suspend,
                   [2, 3]);
  assert.deepEqual(plan([tab(1, 2, {memoryKb: 900 * 1024}), tab(2, 2)], MEMORY,
                        {...DEFAULTS, tabLimitMb: 500}).suspend, [1]);
});

test('Resource Manager follows the rules of sites', () => {
  const settings = {...DEFAULTS, sites: [{site: 'site1.example', policy: 'keep'},
                                         {site: 'site2.example', policy: 'fast'}]};
  assert.deepEqual(plan([tab(1, 900), tab(2, 2)], MEMORY, settings),
                   {pause: [], suspend: [2]});
});

const DAY = new Date(2026, 0, 5, 12);
const file = (fileName, more = {}) =>
    ({fileName, url: 'https://cdn.example/x', referrer: 'https://www.shop.example/a', ...more});

test('File System sorts and names downloads', () => {
  const sort = (name, rules = DEFAULT_RULES) => {
    const rule = findRule(file(name), rules);
    return rule && pathFor(file(name), rule, DAY);
  };
  assert.equal(sort('cat.JPG'), 'Pictures/cat.JPG');
  assert.equal(sort('backup.tar.gz'), 'Archives/backup.tar.gz');
  assert.equal(sort('unknown.xyz'), undefined);
  const rule = {type: 'any', site: 'shop.example', contains: 'bill', then: '',
                folder: 'Bills/{year}', name: '{date} {site} {name}'};
  assert.equal(sort('Bill 7.pdf', [rule]), 'Bills/2026/2026-01-05 shop.example Bill 7.pdf');
  assert.equal(findRule(file('bill.pdf', {referrer: 'https://notshop.example/'}), [rule]),
               undefined);
});

test('File System never leaves the downloads folder', () => {
  const rule = {type: 'any', site: '', contains: '', folder: '../../{name}', name: '{name}'};
  for (const name of ['../../evil.txt', '..\\..\\evil.txt', 'C:\\evil.txt', '...txt']) {
    const result = pathFor(file(name), rule, DAY);
    assert.ok(!result.split('/').includes('..'), result);
    assert.ok(!/[\\:]/.test(result) && !result.startsWith('/'), result);
  }
  assert.equal(cleanPart('con'), '_con');
  assert.equal(cleanPart('name. . '), 'name');
});

test('Automata knows when a site opens', () => {
  assert.ok(opensSite('news.example', '', 'news.example'));
  assert.ok(opensSite('m.news.example', 'other.example', 'news.example'));
  assert.ok(!opensSite('news.example', 'm.news.example', 'news.example'));
  assert.ok(!matchesSite('notnews.example', 'news.example'));
  assert.ok(!matchesSite('', ''));
});

test('Automata knows when it is time', () => {
  const at = (hours, minutes, day = 5) => new Date(2026, 0, day, hours, minutes);
  assert.ok(isDue('18:00', at(17, 59), at(18, 0)));
  assert.ok(!isDue('18:00', at(18, 0), at(18, 1)));
  assert.ok(isDue('23:59', at(23, 58), at(0, 1, 6)));
  assert.ok(!isDue('18:00', at(17, 58), at(17, 59)));
});

test('Automata has fields for every block', () => {
  for (const definitions of [TRIGGERS, ACTIONS]) {
    for (const [type, {label, fields}] of Object.entries(definitions)) {
      const named = [...label.matchAll(/\{(\w+)\}/g)].map(([, key]) => key);
      assert.deepEqual(named.sort(), Object.keys(fields).sort(), type);
      assert.equal(createBlock(definitions, type).type, type);
    }
  }
});

test('Themes are complete and readable', () => {
  const parts = PARTS.flatMap(([, group]) => Object.keys(group)).sort();
  const themes = {...PRESETS};
  for (const color of ['#000000', '#1d2f26', '#767676', '#757575', '#808080', '#ffffff', '#ff0000']) {
    themes[color] = themeFrom(color);
  }
  for (const [name, theme] of Object.entries(themes)) {
    assert.deepEqual(Object.keys(theme).sort(), parts, name);
    for (const color of Object.values(theme)) {
      assert.match(color, /^#[0-9a-f]{6}$/i);
    }
    for (const [text, on] of [['tab_text', 'toolbar'], ['omnibox_text', 'omnibox'],
                              ['ntp_text', 'ntp_background'],
                              ['tab_inactive_text', 'tab_inactive']]) {
      assert.ok(contrast(theme[text], theme[on]) >= 4, `${name}: ${text} on ${on}`);
    }
  }
});
