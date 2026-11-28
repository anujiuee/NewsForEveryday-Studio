"""Public HTTPS retrieval pinned to validated IPs; no proxies, auth or redirects."""
import http.client,ipaddress,socket,ssl,urllib.parse,urllib.request

def fetch(url,limit=1500000):
    u=urllib.parse.urlparse(url)
    if u.scheme!='https' or u.username or u.password or not u.hostname or u.port not in [None,443]:raise ValueError('Public HTTPS sources on443 only')
    addresses={x[4][0] for x in socket.getaddrinfo(u.hostname,443,type=socket.SOCK_STREAM)}
    if not addresses or any(not ipaddress.ip_address(x).is_global for x in addresses):raise ValueError('Private source addresses forbidden')
    approved=sorted(addresses,key=lambda x:(':' in x,x))[:3]
    class Connection(http.client.HTTPSConnection):
        def connect(self):
            if self.host.lower()!=u.hostname.lower():raise ValueError('Unexpected source connection host')
            last=None
            for address in approved:
                try:
                    raw=socket.create_connection((address,443),timeout=10)
                    if raw.getpeername()[0] not in addresses:
                        raw.close();raise ValueError('Source peer differs from validated public address')
                    self.sock=self._context.wrap_socket(raw,server_hostname=u.hostname);return
                except OSError as e:last=e
            raise last or OSError('Source unavailable')
    class Handler(urllib.request.HTTPSHandler):
        def https_open(self,req):return self.do_open(Connection,req,context=ssl.create_default_context())
    class RejectRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self,*args):raise ValueError('Retrieve the verified final public URL directly')
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),Handler(),RejectRedirect())
    with opener.open(urllib.request.Request(url,headers={'User-Agent':'ReelStudio/1.0 evidence retrieval'}),timeout=25) as response:return response.read(limit)
