import os

totals = [0, 0, 0]
for root, folders, files in os.walk('.'):
    for file_name in files:
        if file_name.lower().endswith('.py'):
            file_path = os.path.join(root, file_name)
            with open(file_path, mode='r', encoding='utf-8') as py_file:
                lines = py_file.readlines()
                file_size = os.path.getsize(file_path)
                totals[0] += len(lines)
                totals[1] += file_size
                print(f'{len(lines):>8,}\t{file_size:>16,}\t{file_path}', flush=True)
print(f'{totals[0]:>8,}\t{totals[1]:>16,}', flush=True)