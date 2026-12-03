from flask import Flask, abort, request, jsonify, render_template, send_file, send_from_directory

from werkzeug.utils import secure_filename
import csv
import json
import os
import threading
import uuid

app = Flask(__name__, static_folder='static', template_folder='templates')
@app.route('/')
def home():
    return render_template('index.html')

# Each request contains one small chunk; the complete file may be larger.
app.config['MAX_CONTENT_LENGTH'] = 3 * 1024 * 1024
APP_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_UPLOAD_FOLDER = os.path.join(APP_DIR, 'uploads')
app.config['UPLOAD_FOLDER'] = DEFAULT_UPLOAD_FOLDER
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

UPLOAD_CHUNK_SIZE = 2 * 1024 * 1024
MAX_UPLOAD_SIZE = 1024 * 1024 * 1024
PREVIEW_BYTES = 256 * 1024
RESULT_DISPLAY_LINE_LIMIT = 1000
RESULT_DISPLAY_BYTE_LIMIT = 2 * 1024 * 1024

ALLOWED_EXTENSIONS = {'json', 'xml', 'txt', 'csv'}
_tool_jobs = {}
_tool_jobs_lock = threading.Lock()

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

def _upload_path(filename):
    safe = secure_filename(filename)
    if not safe or safe != os.path.basename(filename):
        abort(400)
    folder = os.path.realpath(app.config['UPLOAD_FOLDER'])
    path = os.path.realpath(os.path.join(folder, safe))
    if os.path.dirname(path) != folder or not os.path.isfile(path):
        abort(404)
    return path


@app.route('/uploads/<filename>/preview', methods=['GET'])
def upload_preview(filename):
    path = _upload_path(filename)
    with open(path, 'rb') as source:
        data = source.read(PREVIEW_BYTES)
    return jsonify({
        'filename': os.path.basename(path),
        'text': data.decode('utf-8', 'replace'),
        'truncated': os.path.getsize(path) > len(data),
    })


# Serve uploaded files
@app.route('/uploads/<path:filename>', methods=['GET'])
def uploaded_file(filename):
    return send_from_directory(app.config['UPLOAD_FOLDER'], filename)

@app.route('/uploads', methods=['POST'])
def upload_file():
    file = request.files.get('file')
    filename = request.form.get('filename')
    chunk_index = request.form.get('chunkIndex', type=int)
    total_chunks = request.form.get('totalChunks', type=int)
    total_size = request.form.get('totalSize', type=int)
    upload_id = request.form.get('uploadId', '')
    if not file or not filename or chunk_index is None or total_chunks is None or total_size is None:
        return jsonify({'error': 'Missing file or chunk metadata'}), 400
    if not allowed_file(filename):
        return jsonify({'error': 'Invalid file type'}), 400
    try:
        upload_id = str(uuid.UUID(upload_id))
    except (ValueError, AttributeError):
        return jsonify({'error': 'Invalid upload ID'}), 400
    if total_size < 0 or total_size > MAX_UPLOAD_SIZE or total_chunks != max(1, (total_size + UPLOAD_CHUNK_SIZE - 1) // UPLOAD_CHUNK_SIZE):
        return jsonify({'error': 'Invalid upload size or chunk count'}), 400
    if chunk_index < 0 or chunk_index >= total_chunks:
        return jsonify({'error': 'Invalid chunk index'}), 400

    expected_start = chunk_index * UPLOAD_CHUNK_SIZE
    expected_length = min(UPLOAD_CHUNK_SIZE, max(0, total_size - expected_start))
    chunk_data = file.read(UPLOAD_CHUNK_SIZE + 1)
    if len(chunk_data) != expected_length:
        return jsonify({'error': 'Chunk size does not match upload metadata'}), 400

    try:
        os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
        temp_filepath = os.path.join(app.config['UPLOAD_FOLDER'], upload_id + '.part')
        current_size = os.path.getsize(temp_filepath) if os.path.exists(temp_filepath) else 0
        if current_size != expected_start:
            return jsonify({'error': 'Chunks must be uploaded once, in order'}), 409

        mode = 'wb' if chunk_index == 0 else 'ab'
        with open(temp_filepath, mode) as output:
            output.write(chunk_data)

        if chunk_index == total_chunks - 1:
            if os.path.getsize(temp_filepath) != total_size:
                os.remove(temp_filepath)
                return jsonify({'error': 'Uploaded file size mismatch'}), 400
            safe_filename = secure_filename(filename)
            final_filepath = os.path.join(app.config['UPLOAD_FOLDER'], safe_filename)
            # On Windows, replacing an existing file can fail when a browser or
            # another tool still has it open. Preserve both uploads by selecting a
            # unique destination instead of overwriting the existing file.
            if os.path.exists(final_filepath):
                stem, extension = os.path.splitext(safe_filename)
                final_filepath = os.path.join(
                    app.config['UPLOAD_FOLDER'],
                    f'{stem}_{upload_id[:8]}{extension}',
                )
            os.replace(temp_filepath, final_filepath)
            return jsonify({'success': True, 'filename': os.path.basename(final_filepath)}), 200
        return jsonify({'success': True, 'chunk': chunk_index}), 200
    except OSError as exc:
        return jsonify({'error': 'Could not store the upload: {0}'.format(exc)}), 500

_MISSING = object()


def _walk_path(value, parts):
    if not parts:
        return value
    head, rest = parts[0], parts[1:]
    if isinstance(value, list):
        if head.isdigit():
            index = int(head)
            if index < 0 or index >= len(value):
                return _MISSING
            return _walk_path(value[index], rest)
        found = []
        for item in value:
            walked = _walk_path(item, parts)
            if walked is not _MISSING:
                found.append(walked)
        return found if found else _MISSING
    if isinstance(value, dict) and head in value:
        return _walk_path(value[head], rest)
    return _MISSING


def _search_key(value, key):
    found = []

    def walk(node):
        if isinstance(node, dict):
            for child_key, child in node.items():
                if child_key == key and not isinstance(child, (dict, list)):
                    found.append(child)
                elif child_key == key and isinstance(child, list) and all(not isinstance(item, (dict, list)) for item in child):
                    found.extend(child)
                else:
                    walk(child)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(value)
    return found if found else _MISSING


def _present(value):
    if value is None or value is _MISSING:
        return ''
    if isinstance(value, list):
        return ' | '.join(_present(item) for item in value)
    if isinstance(value, dict):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, bool):
        return 'true' if value else 'false'
    return value


def _lookup(item, field):
    parts = [part for part in str(field).split('.') if part != '']
    walked = _walk_path(item, parts)
    if walked is _MISSING and len(parts) == 1:
        walked = _search_key(item, parts[0])
    if walked is _MISSING:
        return ''
    return _present(walked)


def _flatten_value(value, prefix, out):
    if isinstance(value, dict):
        if not value:
            if prefix:
                out[prefix] = ''
            return
        for key, child in value.items():
            path = '{0}.{1}'.format(prefix, key) if prefix else str(key)
            _flatten_value(child, path, out)
        return
    if isinstance(value, list):
        if not value:
            if prefix:
                out[prefix] = ''
            return
        if all(not isinstance(item, (dict, list)) for item in value):
            out[prefix] = ' | '.join('' if item is None else _present(item) for item in value)
            return
        grouped = {}
        order = []
        for item in value:
            flat = {}
            _flatten_value(item, prefix, flat)
            for key, item_value in flat.items():
                if key not in grouped:
                    grouped[key] = []
                    order.append(key)
                grouped[key].append('' if item_value is None else str(item_value))
        for key in order:
            out[key] = ' | '.join(grouped[key])
        return
    if prefix:
        out[prefix] = '' if value is None else _present(value)


def _csv_delimiter(params):
    delimiter = params.get('delimiter') or ','
    if not isinstance(delimiter, str) or len(delimiter) != 1 or delimiter in '\r\n':
        return ','
    return delimiter


def _match_value(actual, operator, expected):
    text = '' if actual is None else str(actual)
    expected = '' if expected is None else str(expected)
    try:
        left = float(text)
        right = float(expected)
        numeric = text.strip() != '' and expected.strip() != ''
    except ValueError:
        numeric = False
        left = right = 0.0
    if operator == 'not_equals':
        return left != right if numeric else text != expected
    if operator == 'contains':
        return expected.lower() in text.lower()
    if operator == 'not_contains':
        return expected.lower() not in text.lower()
    if operator == 'starts_with':
        return text.lower().startswith(expected.lower())
    if operator == 'ends_with':
        return text.lower().endswith(expected.lower())
    if operator == 'greater_than':
        return numeric and left > right
    if operator == 'less_than':
        return numeric and left < right
    if operator == 'greater_equal':
        return numeric and left >= right
    if operator == 'less_equal':
        return numeric and left <= right
    return left == right if numeric else text == expected


def _keep_record(record, params):
    conditions = []
    parent = str(params.get('parent') or '').strip()
    if parent and '=' in parent:
        field, expected = (part.strip() for part in parent.split('=', 1))
        conditions.append({'field': field, 'operator': 'equals', 'value': expected})
    for condition in params.get('conditions') or []:
        field = str(condition.get('field') or '').strip()
        if not field:
            continue
        if condition.get('type') == 'attribute' and not field.startswith('@'):
            field = '@' + field
        conditions.append({
            'field': field,
            'operator': condition.get('operator') or 'equals',
            'value': condition.get('value') or '',
        })
    if not conditions:
        return True
    results = [_match_value(_lookup(record, item['field']), item['operator'], item['value']) for item in conditions]
    if str(params.get('logic') or 'AND').upper() == 'OR':
        return any(results)
    return all(results)


def _as_record(item):
    return item if isinstance(item, dict) else {'value': item}


def _json_records(path, array_path):
    try:
        import ijson
    except ImportError:
        ijson = None
    if ijson is not None:
        prefix = 'item' if not array_path else array_path.strip('.') + '.item'
        yielded = False
        with open(path, 'rb') as source:
            for item in ijson.items(source, prefix):
                yielded = True
                yield _as_record(item)
            if yielded or array_path:
                return
            source.seek(0)
            for item in ijson.items(source, ''):
                yield _as_record(item)
        return
    with open(path, 'rb') as source:
        data = json.load(source)
    if array_path:
        for part in array_path.split('.'):
            data = data.get(part, []) if isinstance(data, dict) else []
    if isinstance(data, list):
        for item in data:
            yield _as_record(item)
    else:
        yield _as_record(data)


def _xml_element_value(element, include_attributes):
    value = {}
    if include_attributes:
        for key, attr in element.attrib.items():
            value['@' + key] = attr
    children = list(element)
    if not children:
        text = (element.text or '').strip()
        if not value:
            return text
        if text:
            value['value'] = text
        return value
    for child in children:
        child_value = _xml_element_value(child, include_attributes)
        if child.tag in value:
            existing = value[child.tag]
            if isinstance(existing, list):
                existing.append(child_value)
            else:
                value[child.tag] = [existing, child_value]
        else:
            value[child.tag] = child_value
    return value


def _xml_records(path, record_tag, include_attributes):
    import xml.etree.ElementTree as ET
    stack = []
    for event, element in ET.iterparse(path, events=('start', 'end')):
        if event == 'start':
            stack.append(element)
            continue
        matched = element.tag == record_tag if record_tag else len(stack) == 2
        if matched:
            record = _xml_element_value(element, include_attributes)
            yield record if isinstance(record, dict) else {'value': record}
            element.clear()
        stack.pop()


def _records_for(path, operation, params):
    if operation.startswith('json_'):
        return _json_records(path, str(params.get('array_path') or '').strip())
    include_attributes = params.get('include_attributes', True)
    if isinstance(include_attributes, str):
        include_attributes = include_attributes.lower() != 'false'
    return _xml_records(path, str(params.get('record_tag') or '').strip(), bool(include_attributes))


def _run_tool_job(job_id, path, operation, params):
    try:
        if operation not in {'json_to_csv', 'xml_to_csv', 'json_extract', 'xml_extract', 'json_filter', 'xml_filter'}:
            raise ValueError('Unsupported operation')
        extension = 'json' if operation == 'json_filter' else 'xml' if operation == 'xml_filter' else 'csv'
        output_dir = os.path.join(app.config['UPLOAD_FOLDER'], 'results')
        os.makedirs(output_dir, exist_ok=True)
        output = os.path.join(output_dir, job_id + '.' + extension)
        fields = [field.strip() for field in str(params.get('fields') or '').split(',') if field.strip()]
        count = 0
        with open(output, 'w', encoding='utf-8', newline='') as destination:
            if extension == 'csv' and operation.endswith('_to_csv'):
                writer = csv.writer(destination, delimiter=_csv_delimiter(params), lineterminator='\n')
                headers = []
                seen = set()
                for record in _records_for(path, operation, params):
                    if not _keep_record(record, params):
                        continue
                    flat = {}
                    _flatten_value(record, '', flat)
                    for key in flat:
                        if key not in seen:
                            seen.add(key)
                            headers.append(key)
                if not headers:
                    headers = ['value']
                writer.writerow(headers)
                for record in _records_for(path, operation, params):
                    if not _keep_record(record, params):
                        continue
                    flat = {}
                    _flatten_value(record, '', flat)
                    writer.writerow([flat.get(header, '') for header in headers])
                    count += 1
            elif extension == 'csv':
                writer = csv.writer(destination, delimiter=_csv_delimiter(params), lineterminator='\n')
                header_written = False
                for record in _records_for(path, operation, params):
                    if not _keep_record(record, params):
                        continue
                    if not fields:
                        fields = list(record.keys()) or ['value']
                    if not header_written:
                        writer.writerow(fields)
                        header_written = True
                    writer.writerow([_present(_lookup(record, field)) for field in fields])
                    count += 1
            elif extension == 'json':
                destination.write('[')
                first = True
                for record in _records_for(path, operation, params):
                    if not _keep_record(record, params):
                        continue
                    if not first:
                        destination.write(',')
                    first = False
                    json.dump(record, destination, ensure_ascii=False)
                    count += 1
                destination.write(']')
            else:
                destination.write('<?xml version="1.0" encoding="UTF-8"?>\n<filtered_results>\n')
                for record in _records_for(path, operation, params):
                    if not _keep_record(record, params):
                        continue
                    destination.write('<record>')
                    for key, value in record.items():
                        tag = 'attribute' if key.startswith('@') else 'field'
                        destination.write('<{0} name="{1}">{2}</{0}>'.format(tag, str(key).replace('"', ''), str(value).replace('&', '&amp;').replace('<', '&lt;')))
                    destination.write('</record>\n')
                    count += 1
                destination.write('</filtered_results>\n')
        with _tool_jobs_lock:
            _tool_jobs[job_id].update(status='completed', rows=count, output=output, download_name='tsetools-result.' + extension)
    except Exception as exc:
        with _tool_jobs_lock:
            _tool_jobs[job_id].update(status='failed', error=str(exc))


@app.route('/api/tools/jobs', methods=['POST'])
def create_tool_job():
    payload = request.get_json(silent=True) or {}
    filename = payload.get('filename') or ''
    operation = payload.get('operation') or ''
    params = payload.get('params') or {}
    if not isinstance(params, dict):
        return jsonify({'error': 'Invalid processing parameters'}), 400
    path = _upload_path(filename)
    job_id = str(uuid.uuid4())
    with _tool_jobs_lock:
        _tool_jobs[job_id] = {'id': job_id, 'status': 'queued', 'rows': 0}
    threading.Thread(target=_run_tool_job, args=(job_id, path, operation, params), daemon=True).start()
    return jsonify(_tool_jobs[job_id]), 202


@app.route('/api/tools/jobs/<job_id>', methods=['GET'])
def tool_job_status(job_id):
    with _tool_jobs_lock:
        job = _tool_jobs.get(job_id)
        if not job:
            return jsonify({'error': 'Job not found'}), 404
        return jsonify({key: value for key, value in job.items() if key != 'output'})


@app.route('/api/tools/jobs/<job_id>/download', methods=['GET'])
def download_tool_job(job_id):
    with _tool_jobs_lock:
        job = _tool_jobs.get(job_id)
    if not job or job.get('status') != 'completed':
        return jsonify({'error': 'Job is not complete'}), 409
    return send_file(job['output'], as_attachment=True, download_name=job.get('download_name', 'tsetools-result.csv'))


def result_display_text(path, line_limit=RESULT_DISPLAY_LINE_LIMIT, byte_limit=RESULT_DISPLAY_BYTE_LIMIT):
    """Return result text when it fits on the page, otherwise None.

    A result fits when it has at most line_limit lines and stays within byte_limit.
    The byte limit keeps a single huge line, such as compact JSON, out of the browser.
    """
    chunks = []
    size = 0
    newlines = 0
    with open(path, 'r', encoding='utf-8', newline='') as source:
        while True:
            block = source.read(65536)
            if not block:
                break
            size += len(block.encode('utf-8'))
            if size > byte_limit:
                return None
            newlines += block.count('\n')
            if newlines > line_limit:
                return None
            chunks.append(block)
    text = ''.join(chunks)
    if not text:
        return ''
    line_count = newlines if text.endswith('\n') else newlines + 1
    if line_count > line_limit:
        return None
    return text


@app.route('/api/tools/jobs/<job_id>/preview', methods=['GET'])
def preview_tool_job(job_id):
    with _tool_jobs_lock:
        job = _tool_jobs.get(job_id)
        job = dict(job) if job else None
    if not job or job.get('status') != 'completed' or not job.get('output'):
        return jsonify({'error': 'Job is not complete'}), 409
    try:
        text = result_display_text(job['output'])
    except OSError:
        return jsonify({'error': 'Result is no longer available'}), 404
    if text is None:
        return jsonify({'truncated': True, 'line_limit': RESULT_DISPLAY_LINE_LIMIT})
    return jsonify({'truncated': False, 'text': text, 'line_limit': RESULT_DISPLAY_LINE_LIMIT})


def main():
    host = os.environ.get('TS_TOOLS_HOST', '127.0.0.1')
    port = int(os.environ.get('TS_TOOLS_PORT', '5000'))
    debug = os.environ.get('TS_TOOLS_DEBUG', '0') == '1'
    app.run(host=host, port=port, debug=debug)

if __name__ == '__main__':
    main()
