"""Small independent HTTP client for the two public endpoints in BRIEF.md."""

import json
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from jsonschema.validators import validator_for


class Rejected(Exception):
    """A request was explicitly refused by the server."""


def validate(schema, value, label):
    validator = validator_for(schema)
    validator.check_schema(schema)
    error = next(validator(schema).iter_errors(value), None)
    if error is not None:
        # Response values may contain tokens or private data.
        path = '.'.join(map(str, error.absolute_path)) or '<root>'
        raise AssertionError(f'{label}: schema violation at {path} ({error.validator})')


def post(url, payload, headers):
    request = Request(url, json.dumps(payload).encode(), headers, method='POST')
    try:
        return urlopen(request, timeout=30)
    except HTTPError as error:
        status = error.code
        error.close()
        if 400 <= status < 500 and status != 429:
            raise Rejected(f'HTTP {status}') from None
        raise AssertionError(f'Unexpected HTTP {status}') from None


def fresh_token(base_url, profile):
    with post(base_url + '/api/eval/token', profile,
              {'Content-Type': 'application/json', 'Accept': 'application/json'}) as response:
        result = json.load(response)
    validate({'type': 'object', 'required': ['token'],
              'properties': {'token': {'type': 'string', 'minLength': 1}},
              'additionalProperties': False}, result, 'eval token')
    return result['token']


def read_rpc(response, request_id):
    content_type = response.headers.get_content_type()
    if content_type == 'application/json':
        return json.load(response)
    if content_type != 'text/event-stream':
        raise AssertionError(f'Unexpected MCP content type: {content_type}')

    # An SSE response may include notifications before the response to this request.
    data = []
    for raw_line in response:
        line = raw_line.decode('utf-8').rstrip('\r\n')
        if line.startswith('data:'):
            data.append(line[5:].removeprefix(' '))
        elif line == '' and data:
            message = json.loads('\n'.join(data))
            data.clear()
            if message.get('id') == request_id:
                return message
    raise AssertionError('MCP SSE stream ended before the RPC response')


class MCPClient:
    def __init__(self, base_url, token):
        self.url = base_url + '/mcp'
        self.headers = {
            'Content-Type': 'application/json',
            'Accept': 'application/json, text/event-stream',
        }
        if token is not None:
            self.headers['Authorization'] = 'Bearer ' + token
        self.request_id = 0
        self.tools = {}

    def initialize(self):
        result = self.rpc('initialize', {
            'protocolVersion': '2025-06-18',
            'capabilities': {},
            'clientInfo': {'name': 'twiggy-contract-tests', 'version': '1.0'},
        })
        assert 'tools' in result['capabilities'], 'MCP server must advertise tools'
        self.headers['MCP-Protocol-Version'] = result['protocolVersion']
        with post(self.url, {'jsonrpc': '2.0', 'method': 'notifications/initialized'},
                  self.headers) as response:
            assert response.status == 202, 'Expected MCP notification acceptance'
        return self

    def rpc(self, method, params):
        self.request_id += 1
        message = {'jsonrpc': '2.0', 'id': self.request_id,
                   'method': method, 'params': params}
        with post(self.url, message, self.headers) as response:
            session = response.headers.get('Mcp-Session-Id')
            if session:
                self.headers['Mcp-Session-Id'] = session
            reply = read_rpc(response, self.request_id)
        assert reply.get('jsonrpc') == '2.0', 'Invalid JSON-RPC response version'
        assert reply.get('id') == self.request_id, 'Mismatched JSON-RPC response ID'
        if 'error' in reply:
            raise Rejected(f'{method}: JSON-RPC error')
        return reply['result']

    def list_tools(self):
        params = {}
        seen_cursors = set()
        while True:
            result = self.rpc('tools/list', params)
            for tool in result['tools']:
                name = tool['name']
                assert name not in self.tools, f'Duplicate MCP tool: {name}'
                self.tools[name] = tool
            cursor = result.get('nextCursor')
            if not cursor:
                return self.tools
            assert cursor not in seen_cursors, 'MCP tool listing pagination loop'
            seen_cursors.add(cursor)
            params = {'cursor': cursor}

    def call(self, name, arguments):
        result = self.rpc('tools/call', {'name': name, 'arguments': arguments})
        if result.get('isError'):
            raise Rejected(f'{name}: tool reported an error')
        # M3 requires typed outputs. Structured content is the MCP representation.
        assert 'structuredContent' in result, f'{name}: missing structured output'
        value = result['structuredContent']
        if name in self.tools:
            validate(self.tools[name]['outputSchema'], value, name)
        return value
