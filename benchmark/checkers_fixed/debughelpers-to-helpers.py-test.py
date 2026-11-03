import unittest
import os
import ast

class TestHelpersFunctions(unittest.TestCase):

    def test_attach_enctype_error_multidict_exists(self):
        # Path to the file where the function should be located
        file_path = '../src/flask/helpers.py'

        # Check if the file exists
        self.assertTrue(os.path.exists(file_path), f"{file_path} does not exist")

        # Check if the function is defined in helpers.py
        with open(file_path, 'r') as file:
            tree = ast.parse(file.read())

        function_found = False
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name == 'attach_enctype_error_multidict':
                function_found = True
                break

        self.assertTrue(function_found, "Function 'attach_enctype_error_multidict' not found in helpers.py")

    def test_dump_loader_info_exists(self):
        # Path to the file where the function should be located
        file_path = '../src/flask/helpers.py'

        # Check if the file exists
        self.assertTrue(os.path.exists(file_path), f"{file_path} does not exist")

        # Check if the function is defined in helpers.py
        with open(file_path, 'r') as file:
            tree = ast.parse(file.read())

        function_found = False
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name == '_dump_loader_info':
                function_found = True
                break

        self.assertTrue(function_found, "Function '_dump_loader_info' not found in helpers.py")

    def test_explain_template_loading_attempts_exists(self):
        # Path to the file where the function should be located
        file_path = '../src/flask/helpers.py'

        # Check if the file exists
        self.assertTrue(os.path.exists(file_path), f"{file_path} does not exist")

        # Check if the function is defined in helpers.py
        with open(file_path, 'r') as file:
            tree = ast.parse(file.read())

        function_found = False
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name == 'explain_template_loading_attempts':
                function_found = True
                break

        self.assertTrue(function_found, "Function 'explain_template_loading_attempts' not found in helpers.py")

    def test_functions_not_in_debughelpers(self):
        # Path to the debughelpers.py file
        file_path = '../src/flask/debughelpers.py'

        # Check if the file exists
        self.assertTrue(os.path.exists(file_path), f"{file_path} does not exist")

        # Check if the functions are NOT defined in debughelpers.py
        with open(file_path, 'r') as file:
            tree = ast.parse(file.read())

        functions_to_check = [
            'attach_enctype_error_multidict',
            '_dump_loader_info',
            'explain_template_loading_attempts'
        ]

        for function_name in functions_to_check:
            function_found = False
            for node in ast.walk(tree):
                if isinstance(node, ast.FunctionDef) and node.name == function_name:
                    function_found = True
                    break
            self.assertFalse(function_found, f"Function '{function_name}' should not be in debughelpers.py but was found.")

    def test_helpers_py_imports(self):
        # CS238 FIX C: the original checked 25 exact import strings in helpers.py, which
        # rejects equivalent imports written differently and accepted a version whose
        # top-level imports make `import flask` fail (circular import). Replaced by:
        # helpers.py defines the moved names at module level, and in a fresh interpreter
        # flask imports and exposes them from flask.helpers.
        import subprocess
        import sys

        file_path = '../src/flask/helpers.py'
        self.assertTrue(os.path.exists(file_path), f"{file_path} does not exist")
        with open(file_path, 'r') as file:
            tree = ast.parse(file.read())
        top_level = {node.name for node in tree.body if isinstance(node, ast.FunctionDef)}
        moved = ['attach_enctype_error_multidict', '_dump_loader_info', 'explain_template_loading_attempts']
        missing = [name for name in moved if name not in top_level]
        self.assertFalse(missing, f"not defined at module level in helpers.py: {missing}")

        code = ("import flask, flask.helpers as h; "
                f"assert all(callable(getattr(h, n)) for n in {moved!r})")
        env = dict(os.environ, PYTHONPATH=os.path.abspath('../src'))
        proc = subprocess.run([sys.executable, '-c', code], env=env, capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, f"fresh-interpreter import failed:\n{proc.stderr[-2000:]}")

if __name__ == '__main__':
    unittest.main()
