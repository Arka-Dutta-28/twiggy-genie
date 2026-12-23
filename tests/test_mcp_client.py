"""Local checks for the acceptance-test client's response handling."""

from email.message import Message
from io import BytesIO
import unittest
from unittest.mock import patch

if __package__:
    from . import mcp_client
else:
    import mcp_client

def response(body, content_type='application/json'):
    stream = BytesIO(body.encode())
    stream.headers = Message()
    stream.headers['Content-Type'] = content_type
    return stream


class ClientTests(unittest.TestCase):
    def test_token_shape(self):
        with patch.object(mcp_client, 'post', return_value=response('{"token":"synthetic"}')):
            self.assertEqual(mcp_client.fresh_token('http://unused', {}), 'synthetic')
        for body in ('{}', '{"token":123}', '{"token":""}'):
            with self.subTest(body=body), patch.object(mcp_client, 'post', return_value=response(body)):
                with self.assertRaises(AssertionError):
                    mcp_client.fresh_token('http://unused', {})

    def test_stream_ignores_notifications_before_corresponding_response(self):
        body = ('event: message\ndata: {"jsonrpc":"2.0","method":"notifications/message"}\n\n'
                'event: message\ndata: {"jsonrpc":"2.0",\ndata: "id":1,"result":{}}\n\n')
        self.assertEqual(mcp_client.read_rpc(response(body, 'text/event-stream'), 1)['result'], {})

    def test_tool_error_detected(self):
        client = mcp_client.MCPClient('http://unused', None)
        with patch.object(client, 'rpc', return_value={'isError': True}):
            with self.assertRaises(mcp_client.Rejected):
                client.call('place_order', {})

    def test_malformed_structured_output_fails_not_rejects(self):
        client = mcp_client.MCPClient('http://unused', None)
        client.tools['preview_order'] = {'outputSchema': {
            'type': 'object', 'required': ['confirmationId'],
            'properties': {'confirmationId': {'type': 'string'}},
        }}
        with patch.object(client, 'rpc', return_value={'structuredContent': {'confirmationId': 123}}):
            with self.assertRaises(AssertionError):
                client.call('preview_order', {})


if __name__ == '__main__':
    unittest.main()
