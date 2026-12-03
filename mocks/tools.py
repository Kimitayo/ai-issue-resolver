"""Simulação em memória. Não executa código e não substitui sandbox nem pytest real."""
import difflib
from src.common.schemas import ToolResult
class MockTools:
    def __init__(self):
        self.original = {'average.py': 'def average(values):\n    return sum(values) / len(values)\n'}
        self.files = self.original.copy()
    def list_files(self):
        return ToolResult(ok=True, output='\n'.join(sorted(self.files)))
    def read_file(self, path):
        if path not in self.files: return ToolResult(ok=False,error='Arquivo inexistente')
        return ToolResult(ok=True,output=self.files[path])
    def search_code(self, query):
        return ToolResult(ok=True,output='\n'.join(p for p,c in self.files.items() if query in c))
    def edit_file(self, path, content):
        if path not in self.files: return ToolResult(ok=False,error='Arquivo fora da fixture')
        self.files[path]=content
        return ToolResult(ok=True,output='Arquivo atualizado (mock)')
    def run_tests(self, target=None):
        return ToolResult(ok=False,error='MOCK: testes reais não executados')
    def git_diff(self):
        return ToolResult(ok=True,output=''.join(''.join(difflib.unified_diff(self.original[p].splitlines(True),c.splitlines(True),fromfile='a/'+p,tofile='b/'+p)) for p,c in self.files.items()))
