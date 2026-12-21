import test from 'node:test';
import assert from 'node:assert/strict';
import { McpHttpClient } from '../mcp-http.js';

/** A fetch that answers the handshake, then each later POST from `replies`. */
function fakeFetch(replies) {
    const posts = [];
    const impl = async (url, init) => {
        const body = JSON.parse(init.body);
        posts.push(body);
        const headers = { get: name => (name === 'mcp-session-id' ? 's-1' : null) };
        if (body.method === 'initialize' || body.method === 'notifications/initialized') {
            return { ok: true, status: 200, headers, text: async () => '{}' };
        }
        const next = replies.shift();
        if (next instanceof Error) throw next;
        return { ok: true, status: 200, headers, text: async () => next };
    };
    return { impl, posts };
}

const TOOLS = 'data: ' + JSON.stringify({
    jsonrpc: '2.0',
    id: 2,
    result: {
        tools: [
            { name: 'log_decision', inputSchema: { type: 'object', properties: { agent_id: {}, decision: {}, why: {} } } },
            { name: 'ping', inputSchema: { type: 'object' } },
        ],
    },
}) + '\n';

test('toolArguments lists the names in a tool\'s input schema', async () => {
    const { impl, posts } = fakeFetch([TOOLS]);
    const client = new McpHttpClient('http://x/mcp', { fetchImpl: impl });
    const args = await client.toolArguments('log_decision');
    assert.deepEqual([[...args].sort(), posts.at(-1).method], [['agent_id', 'decision', 'why'], 'tools/list']);
});

test('toolArguments is an empty set for a tool whose schema lists nothing', async () => {
    const { impl } = fakeFetch([TOOLS]);
    const client = new McpHttpClient('http://x/mcp', { fetchImpl: impl });
    assert.equal((await client.toolArguments('ping')).size, 0);
});

test('toolArguments is null for a tool the server does not offer', async () => {
    const { impl } = fakeFetch([TOOLS]);
    const client = new McpHttpClient('http://x/mcp', { fetchImpl: impl });
    assert.equal(await client.toolArguments('report_cost'), null);
});

test('toolArguments is null, never a throw, when the list cannot be read', async () => {
    const { impl } = fakeFetch([new Error('connection reset'), 'not json']);
    const client = new McpHttpClient('http://x/mcp', { fetchImpl: impl, retries: 1 });
    assert.deepEqual([await client.toolArguments('log_decision'), await client.toolArguments('log_decision')], [null, null]);
});
